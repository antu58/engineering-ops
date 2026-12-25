"""离线 CLI 回归：python3 -m unittest discover -s tests -v"""

import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
SKILL = PLUGIN / "skills/engineering-ops"
SCRIPTS = SKILL / "scripts"
RULES = "/.ops.local/\n/ops/.runs/\n"
INDEX = "ops/index.md"
STANDARD = "ops/shared/standards.md"
ENV = "ops/environments/local.md"
BOOK = "ops/runbooks/deploy.md"


class Project(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.root = self.home / "project"
        self.root.mkdir()
        self.command("git", "init", "-q")

    def command(self, *args, fail=None):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, HOME=str(self.home))
        result = subprocess.run(args, cwd=self.root, env=env, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        output = result.stdout.strip()
        self.assertNotIn("Traceback", output)
        if fail is None:
            self.assertEqual(result.returncode, 0, output)
        else:
            self.assertNotEqual(result.returncode, 0, output)
            self.assertIn(fail, output)
        return output

    def runs(self, *args, fail=None):
        return self.command(sys.executable, SCRIPTS / "ops_runs.py", *args, fail=fail)

    def validate(self, fail=None, strict=True):
        flags = ["--strict"] if strict else []
        return self.command(sys.executable, SCRIPTS / "validate_ops.py", *flags, fail=fail)

    def put(self, name, text="", mode="w"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open(mode, encoding="utf-8", newline="") as stream:
            stream.write(text)
        return path

    def template(self, name, target):
        return self.put(target, (SKILL / "assets" / name).read_text(encoding="utf-8"))


class Runs(Project):
    def test_lifecycle_and_scoped_clean(self):
        self.runs("init")
        self.runs("check")
        first = Path(self.runs("start"))
        second = Path(self.runs("start"))
        self.assertNotEqual(first, second)
        self.assertEqual(first.parent, self.root / "ops/.runs")
        self.assertEqual(stat.S_IMODE(first.stat().st_mode), 0o700)
        self.assertIn(f"active ops/.runs/{first.name}", self.runs("list"))
        self.runs("clean", first.name, "--yes", fail="active")
        self.runs("clean", "../", "--yes", fail="运行 ID")
        self.runs("finish", first.name)
        self.assertIn(f"finished ops/.runs/{first.name}", self.runs("list"))
        self.assertIn("预览", self.runs("clean", first.name))
        self.assertTrue(first.exists())
        self.runs("clean", first.name, "--yes")
        self.assertFalse(first.exists())
        self.assertTrue(second.is_dir())
        self.assertEqual(self.command("git", "status", "--porcelain"), "?? .gitignore")
        self.assertFalse((self.root / "tests").exists())

    def test_init_preserves_ignore_and_local_files(self):
        before = "# custom\r\n/ops/.runs/"
        ignore = self.put(".gitignore", before)
        self.runs("check", fail="缺少 .ops.local")
        self.assertEqual(ignore.read_bytes(), before.encode())
        self.runs("init")
        manifest = self.root / ".ops.local/README.md"
        self.assertEqual(stat.S_IMODE(manifest.parent.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(manifest.stat().st_mode), 0o600)
        manifest.write_text("keep")
        self.runs("init")
        self.assertEqual(manifest.read_text(), "keep")
        self.assertEqual(ignore.read_bytes(), (before + "\r\n/.ops.local/\r\n").encode())

    def test_symlinks_and_nested_repositories(self):
        target = self.put("other", "keep")
        ignore = self.root / ".gitignore"
        ignore.symlink_to(target)
        self.runs("init", fail="独立普通文件")
        self.assertEqual(target.read_text(), "keep")
        ignore.unlink()
        local = self.root / ".ops.local"
        local.symlink_to(self.home, target_is_directory=True)
        self.runs("init", fail="非普通项目目录")
        local.unlink()
        self.runs("init")
        path = Path(self.runs("start"))
        self.runs("finish", path.name)
        nested = self.put(path / "unexpected/.git")
        self.runs("clean", path.name, "--yes", fail="非普通项目目录")
        self.assertTrue(nested.exists())

    def test_tracked_before_init_no_write(self):
        self.put("ops/.runs/old/report")
        self.command("git", "add", "ops")
        self.runs("init", fail="Git 跟踪项")
        self.assertFalse((self.root / ".gitignore").exists())
        self.assertFalse((self.root / ".ops.local").exists())


class Validation(Project):
    def setUp(self):
        super().setUp()
        for source, target in (("AGENTS.md", "AGENTS.md"), ("OPS.md", "OPS.md"),
                               ("ops-index.md", INDEX), ("shared-standards.md", STANDARD),
                               ("environment.md", ENV), ("runbook.md", BOOK)):
            self.template(source, target)
        self.put(".gitignore", RULES)

    def test_templates_clean_checkout_and_metadata(self):
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        meta = json.loads((PLUGIN / ".codex-plugin/plugin.json").read_text(encoding="utf-8"))
        agent = (SKILL / "agents/openai.yaml").read_text(encoding="utf-8")
        self.assertEqual(meta["version"], "2.0.2")
        self.assertIn('version: "2.0.2"', skill)
        self.assertIn(meta["interface"]["shortDescription"], agent)
        self.assertIn(meta["interface"]["defaultPrompt"][1], agent)
        self.assertTrue(75 <= len(skill.splitlines()) <= 95)
        for link in re.findall(r"\]\(([^)]+)\)", skill):
            self.assertTrue((SKILL / link).is_file(), link)
        for doc in (skill, (self.root / STANDARD).read_text(encoding="utf-8")):
            for term in ("禁止复制", "ops/shared/", "$SKILL_DIR/scripts/", "check", "start", "finish"):
                self.assertIn(term, doc)
        self.assertIn("0 个错误，0 个警告", self.validate())
        self.assertFalse((self.root / ".ops.local").exists())
        self.runs("init")
        self.validate()

    def test_agents_guidance_warning(self):
        agents = self.root / "AGENTS.md"
        self.assertIn(len(agents.read_text().splitlines()), (2, 3))
        agents.unlink()
        self.assertIn("0 个错误，1 个警告", self.validate(strict=False))
        self.validate("AGENTS.md")
        for text in ("运维看 OPS.md", "排障先加载 engineering-ops", "engineering-ops OPS.md",
                     "<!-- 运维看 engineering-ops 与 OPS.md -->"):
            self.put("AGENTS.md", text)
            self.validate("缺少指路")
        self.put("AGENTS.md", "涉及发布先加载 $engineering-ops，遵照 `OPS.md` → `ops/index.md`。")
        self.validate()

    def test_each_agent_hint_is_required(self):
        parts = ["排障时先加载", "engineering-ops", "OPS.md", "ops/index.md"]
        for part in parts:
            with self.subTest(part=part):
                self.put("AGENTS.md", " ".join(p for p in parts if p != part) + f"\n<!-- {part} -->")
                out = self.validate("运维触发条件" if part == parts[0] else "缺少指路：" + part)
                self.assertIn("0 个错误，1 个警告", out)
        self.assertIn("缺少指路：ops/index.md", self.validate(strict=False))
        self.put("AGENTS.md", "\n[总索引](./ops/index.md)\n", "a")
        self.validate()

    def test_markdown_anchors_and_renamed_headings(self):
        self.put("OPS.md", "\n[环境](ops/index.md#环境契约与准出清单)\n", "a")
        self.put(BOOK, "\n[流程](../../OPS.md#变更四步法) · [漂移](../environments/local.md#声明态与运行态drift-check)\n", "a")
        self.put(ENV, "\n[本页](#定位与拓扑) · [回退](../runbooks/deploy.md#6-止损阈值与回退步骤)\n", "a")
        self.validate()
        self.put(INDEX, (self.root / INDEX).read_text(encoding="utf-8").replace("环境契约与准出清单", "环境"))
        self.put(ENV, "\n[失效](#旧标题)\n", "a")
        out = self.validate("标题锚点不存在：ops/index.md#环境契约与准出清单", strict=False)
        self.assertIn("OPS.md:", out)
        self.assertIn(f"{ENV}#旧标题", out)

    def test_encoded_duplicate_and_external_anchors(self):
        self.put("docs/guide.md", "## **Release** `API`!\n## Release API\n## 预检\n"
                 "Old Notes\n---------\n<a id=\"retained\"></a>\n<!-- ## Hidden -->\n```\n## Example\n```\n")
        self.put(INDEX, "\n[一](../docs/guide.md#release-api) [二](../docs/guide.md#release-api-1)\n"
                 "[预检](../docs/guide.md?ref=main#%E9%A2%84%E6%A3%80) [旧](../docs/guide.md#old-notes)\n"
                 "[别名](../docs/guide.md#retained) [外部](https://example.invalid/docs.md#nothing)\n"
                 "`[示例](../docs/guide.md#hidden)`\n", "a")
        self.validate()
        self.put(INDEX, "\n[假](../docs/guide.md#hidden) [假](../docs/guide.md#example)\n", "a")
        self.put(INDEX, "[参考][missing]\n\n[missing]: ../docs/guide.md#missing\n", "a")
        self.assertEqual(self.validate("标题锚点不存在").count("标题锚点不存在"), 3)

    def test_read_only_book_requires_four_sections(self):
        book = ("# 纯只读排障\n[返回](../index.md) [环境](../environments/local.md)\n"
                "## 授权前提\n只读访问本地实例。\n## 只读前检\n核对目标身份。\n"
                "## 只读排查\n核对运行摘要，保留脱敏证据。\n"
                "## 停止条件\n需要写入即停止，另获授权并转对应变更手册。\n")
        for title in ("# 纯只读排障", "# 服务只读诊断手册", "# 只读排障：连接问题", "# 连接问题\n类型：只读排障"):
            with self.subTest(title=title):
                self.put(BOOK, book.replace("# 纯只读排障", title))
                self.validate()
        for section in ("授权前提", "只读前检", "只读排查", "停止条件"):
            with self.subTest(section=section):
                self.put(BOOK, book.replace("## " + section, "## 其他"))
                self.validate(section)
        self.put(BOOK, book.partition("## 停止条件")[0] + "## 停止条件\n<!-- 空 -->")
        self.validate("停止条件章节为空")
        for title in ("# 部署\n<!-- 类型：只读排障 -->", "# 非只读排障", "# 只读排障与发布",
                      "# 发布前核对\n```\n类型：只读诊断\n```"):
            with self.subTest(title=title):
                self.put(BOOK, book.replace("# 纯只读排障", title))
                self.validate("备份验证")
        for change in ("## 最小受控变更\n切换版本。", "## 发布\n切换版本。", "- [受控变更] 切换版本。"):
            with self.subTest(change=change):
                self.put(BOOK, book + change)
                self.validate("备份验证")

    def test_checklist_tables_use_markers_not_headers(self):
        for label in ("标记", "状态", "覆盖", "类型"):
            self.put(ENV, f"\n| {label} | 说明 |\n| --- | --- |\n| 本地 | 只读 |\n", "a")
        self.validate()
        source = (self.root / ENV).read_text(encoding="utf-8")
        table = "\n| 核对 | 操作 |\n| --- | --- |\n| [只读核验] | 核版本 |\n"
        self.put(ENV, source + table)
        self.validate()
        for row in ("| 未标注 | 核版本 |", "| [只读核验][人工必核] | 核版本 |", "| [人工必核] | |"):
            with self.subTest(row=row):
                self.put(ENV, source + table.replace("| [只读核验]", row + "\n| [只读核验]"))
                self.validate("恰选一个标记")
        self.put(ENV, source + "\n示例：`foo/bar.sh`。\n")
        self.validate("脚本不存在：foo/bar.sh")

    def test_ci_without_private_directory_and_workstation_check(self):
        self.validate()
        self.runs("check", fail="缺少 .ops.local")
        self.assertFalse((self.root / ".ops.local").exists())
        self.put(".gitignore", "/ops/.runs/\n")
        self.validate("/.ops.local/")
        self.runs("init")
        self.runs("check")
        self.validate()
        (self.root / ".ops.local").chmod(0o750)
        self.runs("check", fail="0700")
        self.validate("0700")

    def test_standalone_manifests_and_workflow(self):
        codex = json.loads((PLUGIN / ".codex-plugin/plugin.json").read_text(encoding="utf-8"))
        claude = json.loads((PLUGIN / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
        url = "https://github.com/antu58/engineering-ops"
        self.assertEqual(codex.pop("interface")["websiteURL"], url)
        self.assertEqual(codex, claude)
        for key in ("homepage", "repository"):
            self.assertEqual(codex[key], url)
        self.assertEqual(codex["skills"], "./skills/")
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        for term in ("纯只读排障", "停止条件", "另获授权", "漂移检查", "占位脚本路径",
                     "干净检出", "validate_ops.py", "--strict", "ops_runs.py init", "ops_runs.py check", "0700"):
            self.assertIn(term, skill)

    def test_root_mutual_links_and_strict_warning(self):
        self.put("OPS.md", "[索引](ops/index.md)\n")
        self.assertIn("1 个警告", self.validate(strict=False))
        self.validate("80–150")
        self.put("OPS.md", "仅文字 ops/index.md\n`[索引](ops/index.md)`")
        self.validate("缺少到 ops/index.md", strict=False)
        self.put(INDEX, "[假链接](https://example.invalid/OPS.md)")
        self.validate("缺少到 OPS.md")

    def test_registration_and_backlinks(self):
        self.template("environment.md", "ops/environments/dev.md")
        self.template("runbook.md", "ops/runbooks/upgrade.md")
        self.put(INDEX, "\n<!-- [dev](environments/dev.md) -->\n```\n[升级](runbooks/upgrade.md)\n```\n", "a")
        out = self.validate("未登记 ops/environments/dev.md")
        self.assertIn("未登记 ops/runbooks/upgrade.md", out)
        self.put(INDEX, "\n[dev](environments/dev.md) · [升级](runbooks/upgrade.md)\n", "a")
        self.validate()
        self.put(ENV, "缺回链")
        self.put(BOOK, "缺回链")
        out = self.validate(f"{ENV}：缺少回链")
        self.assertIn(f"{BOOK}：缺少回链", out)
        self.assertIn("缺少适用环境链接", out)

    def test_environment_boundaries_and_checklist(self):
        self.put(ENV, "[返回](../index.md)\n<!-- 允许：读 -->\n```\n禁止：写\n- [漂移检查] 不算\n```\n"
                 "- [未知] 无标记\n1. [只读核验][人工必核] 冲突\n* [漂移检查]\n")
        out = self.validate("缺少允许操作边界")
        self.assertIn("缺少禁止操作边界", out)
        self.assertEqual(out.count("恰选一个标记"), 3)
        self.assertIn("缺少 [漂移检查]", out)
        self.put(ENV, "[返回](../index.md)\n允许：只读\n禁止：写入\n| 前置 | 范围 |\n| --- | --- |\n"
                 "| 沙箱 | 本机 |\n\n## 清单\n| 状态 | 判据 |\n| --- | --- |\n| [漂移检查] | 摘要相同 |\n")
        self.validate()
        self.put(ENV, "| [未知] | 非法 |\n", "a")
        self.validate("恰选一个标记")

    def test_six_runbook_sections_required_in_order(self):
        text = (self.root / BOOK).read_text(encoding="utf-8")
        labels = ("授权前提", "只读前检", "备份验证", "最小受控变更", "独立回读与漂移复核", "止损与回退")
        for number, label in enumerate(labels, 1):
            with self.subTest(label=label):
                self.put(BOOK, re.sub(rf"^## {number}\. .*", "正文", text, flags=re.M))
                self.validate(label)
        before, change = text.split("## 4.")
        intro, backup = before.split("## 3.")
        self.put(BOOK, intro + "## 4." + change + "## 3." + backup)
        self.validate("顺序错误")
        self.put(BOOK, text.partition("## 6.")[0] + "```\n## 止损与回退\n```\n")
        self.validate("止损与回退")
        self.put(BOOK, text.partition("## 6.")[0] + "## 止损与回退\n<!-- 未填写 -->")
        self.validate("止损与回退章节为空")

    def test_monorepo_commands_and_variables(self):
        self.put("apps/web/src/probe.ts")
        self.put("src/root.ts")
        self.put(BOOK, '\n`python3 "$SKILL_DIR/scripts/ops_runs.py" check`\n'
                 '`python3 "${SKILL_DIR:?}/scripts/validate_ops.py" --strict`\n'
                 '[外部](${TOOLS}/scripts/other.py) · `$BIN/tools/more.sh`\n'
                 '`npm --prefix apps/web test -- src/probe.ts` · `src/root.ts`\n'
                 '```sh\npnpm --dir ./apps/web test src/probe.ts && node src/root.ts\n'
                 'yarn --cwd "apps/web" test src/probe.ts\n(cd apps/web && node src/probe.ts)\n'
                 'cd apps/web && node src/probe.ts\nnode src/probe.ts\n```\n'
                 '```sh\nnode src/root.ts\n```\n', "a")
        self.validate()
        self.put(BOOK, "\n`npm --prefix=apps/web test src/root.ts` · `$BIN/tools/run.sh` · `ops/shared/dead.sh`\n", "a")
        out = self.validate("脚本不存在：apps/web/src/root.ts")
        self.assertIn("脚本不存在：ops/shared/dead.sh", out)

    def test_dead_scripts_and_unsafe_links(self):
        self.put(ENV, "\n[脚本](../scripts/missing.py)\n", "a")
        self.put(STANDARD, "\n```sh\npython3 tools/missing.py\npython3 dead.py\n```\n", "a")
        self.put(BOOK, "\n[私有](../../.ops.local/README.md) · [越界](../../../outside)\n", "a")
        out = self.validate("脚本不存在：ops/scripts/missing.py")
        self.assertIn("脚本不存在：tools/missing.py", out)
        self.assertIn("脚本不存在：dead.py", out)
        self.assertEqual(out.count("路径越界"), 2)

    def test_public_scripts_and_architecture_alias(self):
        for name in ("__init__.py", "README.md", "types.d.ts", "meta.json", "lib/helper.py"):
            self.put("ops/shared/" + name)
        self.put("ops/shared/probe.py")
        self.put("ops/scripts/smoke.sh")
        self.put("ops/scripts/deploy").chmod(0o755)
        self.put(BOOK, "\n`ops/shared/probe.py`\n", "a")
        out = self.validate("未登记公共脚本：ops/shared/probe.py", strict=False)
        self.assertEqual(out.count("未登记公共脚本"), 3)
        self.put(STANDARD, "\n[探针](probe.py) · `ops/scripts/deploy`\n", "a")
        self.put(INDEX, "\n`ops/scripts/smoke.sh`\n", "a")
        self.validate()
        (self.root / STANDARD).rename(self.root / "ops/shared/architecture.md")
        for doc in (INDEX, ENV):
            self.put(doc, (self.root / doc).read_text(encoding="utf-8").replace("standards.md", "architecture.md"))
        self.validate()

    def test_skill_copies_and_private_tree(self):
        self.put("ops/.runs/id/validate_ops.py")
        self.put("ops/.runs/id/notes.md", "[死链](private)")
        self.validate()
        self.put("ops/shared/ops_runs.py")
        self.put("ops/nested/tools/validate_ops.py")
        self.put(INDEX, "\n[已登记仍违规](shared/ops_runs.py)\n", "a")
        self.assertEqual(self.validate("禁止复制 Skill 脚本").count("禁止复制 Skill 脚本"), 2)

    def test_local_permissions_and_ignored_rules(self):
        self.runs("init")
        local = self.root / ".ops.local"
        local.chmod(0o755)
        self.runs("start", fail="0700")
        self.validate("0700")
        local.chmod(0o700)
        for rule in RULES.splitlines():
            for content in (RULES.replace(rule, rule[1:]), RULES + "!" + rule + "\n"):
                self.put(".gitignore", content)
                self.runs("start", fail=rule)
                self.validate(rule)
        self.put(".gitignore", RULES + "/ops/\n")
        self.validate("被忽略")
        self.put(".gitignore", RULES)
        self.put("ops/.gitignore", "!.runs/\n")
        self.validate("忽略失效")
        self.assertFalse((self.root / "ops/.runs").exists())

    def test_forced_tracking_not_repaired_silently(self):
        self.runs("init")
        for name in (".ops.local/mapping", "ops/.runs/id/report"):
            path = self.put(name)
            self.command("git", "add", "-f", name)
            self.runs("check", fail="Git 跟踪项")
            self.validate("Git 跟踪项")
            self.assertEqual(self.command("git", "ls-files"), name)
            self.command("git", "rm", "--cached", "-q", name)
            self.assertTrue(path.exists())


if __name__ == "__main__":
    unittest.main()
