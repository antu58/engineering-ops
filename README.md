# engineering-ops · 工程运维

一次发布前，怎样确认连对了环境、运行状态与 Git 声明一致、上一版确实能恢复？这个 Agent Skill 用环境契约和操作手册组织工程运维治理，把声明防漂移、凭据与记录隔离、变更与回退准出落实到每次操作。复用项目现有工具，适用于 Web、后端、桌面、移动端、自托管和云原生项目。

## 安装

官方源：[antu58/engineering-ops](https://github.com/antu58/engineering-ops)。选择一种方式即可，避免同一工具重复加载。

```sh
npx skills add antu58/engineering-ops
```

也可按工具全局安装（需要 Node.js 和 npx）：

| 工具 | 命令 |
| --- | --- |
| Codex | `npx skills add antu58/engineering-ops -a codex -g -y` |
| Claude Code | `npx skills add antu58/engineering-ops -a claude-code -g -y` |
| Pi | `npx skills add antu58/engineering-ops -a pi -g -y` |
| Antigravity | `npx skills add antu58/engineering-ops -a antigravity -g -y` |

**手动安装或多工具共用一份源码**（macOS / Linux）：在本地克隆一次，把 `skills/engineering-ops/` 链接到工具的 Skills 目录。示例只创建新链接，不覆盖已有安装。

```sh
git clone https://github.com/antu58/engineering-ops.git
cd engineering-ops
SKILL_DIR="$PWD/skills/engineering-ops"
# 任选目标目录；也可换成 ~/.claude/skills、~/.pi/agent/skills 或 ~/.gemini/config/skills
target="$HOME/.codex/skills"
mkdir -p "$target"
link="$target/engineering-ops"
if [ ! -e "$link" ] && [ ! -L "$link" ]; then ln -s "$SKILL_DIR" "$link"; fi
```

软链安装在克隆目录执行 `git pull --ff-only` 即可更新。仓库也提供 [Codex](.codex-plugin/plugin.json) 和 [Claude Code](.claude-plugin/plugin.json) 插件清单；在仓库根执行 `claude --plugin-dir .` 可临时加载插件。

## 快速上手

在业务项目打开新会话，向 Agent 说明任务，例如：

```text
$engineering-ops 按现有声明和运维预案初始化 OPS.md 与 ops/index.md，补齐本地环境契约和部署手册。不连接远端。
$engineering-ops 只读核对获准环境的基线、候选版本、备份与回退条件。列出声明漂移、准出阻塞项和最小补齐步骤，不执行发布。
```

获准初始化时，Agent 会检查项目根 `AGENTS.md`，缺失则新建，已有则仅补缺，不复制运维章程。标准指引如下：

```md
涉及环境连接、排障、备份升级、配置变更、漂移核对或发布回退时，先加载 `engineering-ops` Skill。
按 [OPS.md](OPS.md) → [ops/index.md](ops/index.md) 执行，默认只读，写操作须先获明确授权。
```

**先按环境定边界，再按场景选手册。** [六份模板](skills/engineering-ops/assets/) 以 `local` 和 `deploy` 为例。以下是业务项目的目录，不是 Skill 的安装目录；按实际环境与风险裁剪。

```text
AGENTS.md                       # Skill 触发条件和运维入口
OPS.md                          # 授权、变更、回退、准出与清场流程
.ops.local/                     # 本地环境映射与受控引用，0700，不入 Git
ops/
├── index.md                    # OKF 风格总索引：职责、变更对象、风险、入口
├── shared/standards.md         # 公共架构、声明、凭据治理与脚本登记
├── environments/local.md       # 每环境一份：拓扑、边界、预检、漂移清单与恢复锚点
├── runbooks/deploy.md          # 每场景一份：只读排障四节，变更、发布与回退六节
├── scripts/                    # 可选的项目脚本，原生工具可留在所属工程
└── .runs/<ID>/                 # 单次脱敏运维记录，不入 Git
```

- **默认只读**：先确认目标、身份与权限；缺条件标 `BLOCKED`。纯只读手册在一级标题或文首「类型」声明只读排障或只读诊断，保留授权、前检、只读排查与停止条件。不创建快照、不重启、不回退。需要变更时停止，另获授权后转对应手册。
- **变更四步法**：基线与差异 → 备份验证 → 最小受控变更 → 独立核验与防漂移检查。操作前后对照 Git 声明核制品摘要、契约、网络策略和配置摘要。遇到意外差异立即阻断，按获准预案恢复或审查回写后复核。
- **凭据与记录隔离**：优先使用密钥库或短期身份，按需内存注入。密钥不进命令参数、日志、报告、记录或 Git。原始备份留在受控库，运行记录只存脱敏引用。

[engineering-test](https://github.com/antu58/engineering-test) 负责需求回归和业务验收。测试准出不授权部署，部署成功也不等于业务验收通过。上线后按 `TESTING.md` 和对应环境测试清单另行授权、独立核验，证据留在 `tests/.runs/`，不混入运维记录。

## 离线校验与 Git 隔离

需要 Git 和 Python 3.9+，无需第三方 Python 包。在**业务 Git 仓库根目录**运行，`SKILL_DIR` 设为已安装 Skill 的绝对路径。不要复制 Skill 脚本到业务仓。

**CI / 干净检出**：直接执行离线校验，不需要创建 `.ops.local/`。根 `.gitignore` 须精确包含 `/.ops.local/` 与 `/ops/.runs/`，实际生效且无 Git 跟踪项。

```sh
python3 "${SKILL_DIR:?}/scripts/validate_ops.py" --strict
```

校验器检查入口互链、Markdown 标题锚点、环境清单标记、手册章节、脚本引用与 Git 隔离。根 `AGENTS.md` 缺失，或未写明运维触发条件、`engineering-ops`、`OPS.md` 和 `ops/index.md` 时会发出警告。`--strict` 下警告也会失败。**离线校验不连接远端，不能证明运行态无漂移或备份可恢复。**

**本地工作站**：首次获准后用 `init` 补根忽略规则和本地清单。每次连接前用 `check` 核对隔离和 `.ops.local/` 的所有者与 `0700` 权限，不读取凭据值。

```sh
ops() { python3 "${SKILL_DIR:?}/scripts/ops_runs.py" "$@"; }
ops init    # 仅首次获准时执行，不生成业务文档
ops check || exit 1
```

仅在获准记录时分配运行目录；已有调度器管理记录时复用其目录。隔离或重定向失败不落盘。

```sh
RUN_DIR=$(ops start) || exit 1
export RUN_DIR
# 将每个工具的脱敏输出显式指向 "$RUN_DIR"，保留实际操作的退出码。
ops finish "${RUN_DIR##*/}"   # 所有写入进程退出后调用，只标记结束
ops list
ops clean "${RUN_DIR##*/}"    # 仅预览；确认无人使用且获准后才加 --yes
```

## 验证本仓库

在本仓库根目录运行离线回归。用例在临时 Git 仓库中执行，覆盖模板、触发指引、文档锚点、环境与手册、脚本路径、Git 隔离及记录生命周期。

```sh
python3 -m unittest discover -s tests -v
```

[完整工作流](skills/engineering-ops/SKILL.md) · [MIT License](LICENSE)
