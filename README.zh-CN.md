# AI-DLC × GitHub Projects

[English](README.md)

> 基于 **AI-DLC 2.0**：开源参考实现 [awslabs/aidlc-workflows](https://github.com/awslabs/aidlc-workflows) **v2.11.5**。

> **示例代码**：本仓库是亚马逊云科技博客的配套示例，用于学习和评估，不是受支持的产品，也不是可直接用于生产的平台。用于真实项目前，请在自己的环境中审查、调整并完成安全测试（见[安全注意事项](#安全注意事项)）。

很多传统企业已经用 GitHub 托管代码、协作开发，但内部研发流程并不规范，也没有业务和研发共用的敏捷看板：需求靠邮件和表格传递，一个需求什么时候进入下一步、由谁确认，往往由各个团队自行约定。本示例把两样东西组合起来：**GitHub Projects（v2）** 提供标准化的研发管理平台，与代码、Issue、Pull Request 在同一处；**AI-DLC 2.0（AI-Driven Development Life Cycle）** 提供看板的设计方法：看板分几列、卡片什么时候流转、每一步由 AI 还是由人完成、哪些节点必须由人审批。最终业务和研发共用**一张看板**，AI 负责生成，人通过 issue 评论指令、PR Review 和部署审批来审批每一个关键节点。

- **一张板，两种人**：看板的列就是 AI-DLC 的关键节点，“🤖 AI 执行”和“👤 人工 Gate”交替出现，一眼看出工作卡在谁身上。
- **AI 产出、人审批**：AI 生成立项、需求、设计文档和代码，以 GitHub App bot 的身份提交 PR；审批只能由对应 GitHub team 的成员完成。
- **Gate 可强制、可审计**：审批不靠拖卡片。文档 Gate 用 Issue 评论指令（`/approve`、`/changes`、`/reject` 等），由 workflow 校验评论人所属 team；代码 Gate 是受 ruleset 保护的 PR Review；上线 Gate 是 GitHub Actions 的环境审批。
- **AI 可替换**：看板、Gate、产物格式与具体 AI 工具无关。本示例使用 **Kiro CLI**（在开发者本机运行），并以 **GitHub Copilot cloud agent** 为例提供了替换路径（改一个仓库变量即可）；其他支持 Agent Skills 规范的 AI 工具，按其要求的目录放置 skill 后也可以使用。
- **可复用**：一条命令为新倡议生成完整配置的仓库 + 看板；列、字段、视图、标签、Gate 规则都定义在一个 JSON 配置文件里。

示例产品是虚构的 **会员积分系统**（Python FastAPI）。模板中只有 `/health` 骨架，功能由 AI 按 Unit 逐个生成。

## 工作方式

```
业务：Intent 表单 ──► 💡 意图池
开发：python tools/aidlc.py run <N>
   ──► 🤖 立项分析 ──► 👤 Go/No-Go（业务发起人）
   ──► 🤖 需求拆解 ──► 👤 需求评审（PO）
   ──► 🤖 设计与拆分 ──► 👤 设计&Bolt评审（架构师 + PO）
   ──► 自动创建 Unit 子 issue，排入 Bolt（迭代）
每个 Unit：
   ──► 🤖 Bolt构建中（AI 写代码和测试、开 PR）──► 👤 代码评审（开发负责人，PR Review）
   ──► 🧪 构建测试 ──► 👤 上线审批（发布负责人，production 环境）
   ──► 📈 运行反馈 ──► ✅ 完成          （Incident 反馈形成新的 Intent）
```

| Gate 类型 | 审批人 | 方式 | 强制机制 |
|---|---|---|---|
| 文档 Gate（Go/No-Go、需求评审、设计评审） | `aidlc-business`、`aidlc-po`、`aidlc-architects` | 在 Intent issue 下评论 `/approve` 或 `/changes <原因>` | `gate-command.yml` 校验 team 成员身份，再由 GitHub App 合并产物 PR |
| 代码 Gate | `aidlc-dev-leads` | PR Review（Approve / Request changes） | 默认分支 ruleset：至少 1 个批准（含 Code Owners） |
| 上线 Gate | `aidlc-release` | 在 Actions 中 Review deployments | `production` 环境的 required reviewers |

## 目录

```
platform/                  平台：配置单一事实来源 + bootstrap 脚本（由 org owner 运行）
  config/aidlc.config.json   列、字段、视图、标签、teams、Gate 规则
  bootstrap/                 setup_org.py、new_project.py、setup_app_secrets.py、sync_config.py、export_project.py、
                             publish_template.sh（只打印命令）
  env/members.example.json   角色成员文件示例（占位 GitHub 用户名）
  tests/                     单元测试（只用标准库，不联网）
project-template/          GitHub 模板仓库的源码，每个新项目由它生成
  .github/                   Issue 表单、CODEOWNERS、workflows、Actions 脚本、配置副本
  tools/aidlc.py             本地 AI runner（及 prompts、AI 规则生成脚本）
  aidlc/rules/               AI 规则单一来源（生成 Kiro steering、AGENTS.md、Copilot 指令）
  aidlc/upstream/v2.11.5/    awslabs/aidlc-workflows v2.11.5 部分文件的原样副本（MIT-0）
  app/ tests/ tests-js/      FastAPI 示例骨架与测试
docs/                      落地手册、GHEC + Copilot 迁移指南、UI 清单、自动化契约
```

`project-template/` 需要**单独推送为一个仓库**（例如 `<your-org>/aidlc-project-template`）并标记为 template repository——GitHub 模板总是以整个仓库为单位。`platform/bootstrap/publish_template.sh` 会打印这一步的完整命令（只打印，不执行）。

## 前置条件

- 一个你拥有 **Organization owner** 权限的 GitHub 组织。GitHub Free 可用于评估，但项目仓库需为 **public**（Free 计划下 private 仓库不支持 rulesets 与环境 required reviewers）；GitHub Team / Enterprise Cloud 可用 private 仓库。
- Python 3.11+（bootstrap 与 runner 只用标准库）、`git`、`openssl`。
- [GitHub CLI](https://cli.github.com/) 2.48 及以上，并具备 `project`、`admin:org` scope：`gh auth refresh -h github.com -s project,admin:org`。
- AI：一个负责生成产物和代码的 AI 编码工具。本示例使用 **Kiro CLI**（开发者本机已安装并登录：`kiro-cli login`）；也可以换成其他 AI 工具，例如 **GitHub Copilot cloud agent**（需要组织开通 Copilot Business/Enterprise 并启用 cloud agent），见[选择 AI](#选择-ai)。
- 至少两个 GitHub 账号，用于演示业务侧与工程侧 Gate 的职责分离。

> GitHub Models（`actions/ai-inference` + `models: read`）已于 2026-07-30 退役，本示例不使用它；AI 由开发者选用的 AI 编码工具提供（本示例为 Kiro CLI）。

## 快速开始

以下命令默认在 `platform/` 目录下执行。所有写 GitHub 的脚本都支持 `--dry-run`（只读查询照常执行，写操作只打印计划）和 `--offline`（完全不联网），建议先用 `--dry-run`。

```bash
cd platform

# 1. 校验配置并同步到 ../project-template（只写本地文件）
python3 bootstrap/sync_config.py

# 2. 把 project-template/ 推送为模板仓库（必须在 setup_org.py 之前；脚本只打印命令）
bash bootstrap/publish_template.sh <your-org>            # GitHub Team / GHEC 可加 --private

# 3. 一次性初始化 org：Issue Types、5 个 aidlc-* teams 及成员、模板 Project（字段/视图/关闭内置 workflows）
cp env/members.example.json env/<your-team>.json         # 把占位用户名换成真实 GitHub 用户名
python3 bootstrap/setup_org.py --org <your-org> --members-file env/<your-team>.json --dry-run
python3 bootstrap/setup_org.py --org <your-org> --members-file env/<your-team>.json
#    按输出末尾的清单（或 docs/ui-checklist.md）完成少量 UI 步骤

# 4. 创建 GitHub App（AI 身份，最小权限见 docs/playbook.md 第 9.2 节）并安装到 org，然后写入 org 变量/密钥
python3 bootstrap/setup_app_secrets.py --org <your-org> --app-id <APP_ID> --key-file <私钥.pem 路径>

# 5. 新建项目：仓库（来自模板）+ 看板（复制模板 Project）+ 标签 + 权限 + production 环境 + ruleset + 仓库变量
python3 bootstrap/new_project.py --org <your-org> --repo loyalty-points --title "会员积分系统" --ai-agent Kiro --dry-run
python3 bootstrap/new_project.py --org <your-org> --repo loyalty-points --title "会员积分系统" --ai-agent Kiro
```

- Copilot 路径用 `--ai-agent Copilot`；GitHub Team / GHEC 用 `--visibility private`；默认禁止部署触发者自己审批，一人兼任开发和发布负责人的测试环境才加 `--allow-self-review`；模板仓库名不是 `aidlc-project-template` 时加 `--template-repo <name>`。
- 模板 `CODEOWNERS` 中的占位 org `your-org` 会被 `new_project.py` 自动替换为实际 org。

在新项目仓库的本地克隆中推进一个 Intent：

```bash
gh repo clone <your-org>/loyalty-points && cd loyalty-points
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp tools/.env.example tools/.env      # 填写 AIDLC_APP_ID、AIDLC_APP_KEY_FILE（私钥放在仓库之外）
set -a; source tools/.env; set +a
python3 tools/aidlc.py status 1
python3 tools/aidlc.py run 1                        # 执行 issue #1 的下一个 AI 阶段
python3 tools/aidlc.py run 1 --dry-run --offline    # 离线演练，不访问 GitHub
```

审批人在 Intent 下用 `Q1: B` 回答澄清问题、用 `/approve` 审批。完整命令（含需要由人执行 `git push` 的手动推送模式 `--manual-push` + `publish`）见 `project-template/README.md` 与 `docs/playbook.md`。

## 选择 AI

| 维度 | 本文环境 | 可选 Agent（以 GitHub Copilot 为例） |
|---|---|---|
| AI 工具 | Kiro CLI | GitHub Copilot cloud agent |
| 设置 | 仓库变量 `AIDLC_AI_AGENT=Kiro` | `AIDLC_AI_AGENT=Copilot`（或单次 `--agent copilot`） |
| AI 在哪里运行 | 开发者本机，`kiro-cli chat --no-interactive` | GitHub 托管的 Copilot 环境 |
| `run <N>` 做什么 | 调用 Kiro 生成，runner 提交、推送、开 PR、推进看板 | 在 issue 上贴出完整的阶段任务说明并指派给 `@copilot`；文档阶段由 `finalize <N>` 推进到 Gate，代码 PR 由 `code-pr.yml` 推进 |
| AI 规则 | `.kiro/steering/aidlc.md` | `AGENTS.md`、`.github/copilot-instructions.md` |

规则文件都由 `tools/sync_ai_rules.py` 从 `project-template/aidlc/rules/aidlc-core.md` 生成。从 GitHub Free 评估环境迁移到 GitHub Enterprise Cloud（并可选换用 Copilot）的步骤见 `docs/ghec-migration.md`。

## 测试

```bash
python3 -m unittest discover -s platform/tests          # 平台单元测试 + 离线端到端测试
node project-template/tests-js/lib.test.js              # Actions 公共库测试（Node.js 20+）
cd project-template && python3 -m venv /tmp/aidlc-venv && /tmp/aidlc-venv/bin/pip install -r requirements.txt \
  && /tmp/aidlc-venv/bin/python -m pytest -q            # 示例应用测试
```

## 限制与适用范围

- **GitHub 计划差异。** 在 GitHub Free 上，分支保护、必需审查人和部署审批规则只对 **public** 仓库生效，因此本示例的测试环境使用 public 仓库。按 [GitHub's plans](https://docs.github.com/en/get-started/learning-about-github/githubs-plans) 的说明，private 仓库的分支保护和必需审查人从 GitHub Team 起提供，部署审批规则需要 GitHub Enterprise。在 private 仓库上强制执行这些 Gate，需要相应的付费计划。
- **与 AI-DLC v2 的差异。** v2 在每个步骤结束时都有一道人工审批门，阶段之间还有自动验证门。本示例参照 v2.11.5 的阶段定义编写了精简规则，没有运行 v2 自带的工作流引擎：人工审批合并为看板上的 5 个 Gate（立项、需求、设计三个文档 Gate，加上代码评审和上线审批），自动验证门只用合并前的程序检查部分替代，例如设计 Gate 通过前校验 Unit 清单、代码合并前必须通过 CI 测试。
- **审批的强制边界。** 代码 Gate 和上线 Gate 使用 GitHub 的分支规则和环境审批；文档 Gate 由示例的工作流校验审批人后，再由 GitHub App 合并产物 PR，因此依赖 App 私钥的妥善保管。组织和仓库管理员默认可以绕过部分保护规则，上线审批中任意 1 名审批人批准即可通过。bootstrap 默认已禁止部署触发者自审，并把 CI 设为合并的必需检查；用于生产时还应收紧绕过名单。
- **本机 AI 的权限。** `aidlc-board` skill 只限制 AI 提交哪些路径，不限制 AI 在开发者本机能执行什么操作，应在专用的工作目录或开发机上运行，GitHub App 私钥也只发给少数负责驱动 AI 的开发者。
- **组织级共享的审批 team。** 同一组织内的所有项目使用同一组 5 个审批 team，不同事业部需要不同审批人时，需要拆分组织或扩展配置。
- **Copilot 路径尚未实测。** [选择 AI](#选择-ai) 中的 Copilot 行为均来自 GitHub 文档，尚未端到端实测；启用 SAML SSO 或 Enterprise Managed Users 的组织，还需要验证令牌授权和 App 对组织级 Project 的访问。
- **结果的范围。** 配套博客中的数字都来自一次测试，是单次观察值。测试覆盖了每一类 Gate，完成了 2 个 Unit 的上线；Intent 级的上线验收、`/reject`、`/accept-as-is` 等路径没有端到端运行。

## 安全注意事项

- **GitHub App 私钥**：持有者可以在 App 安装的所有仓库中以 bot 身份操作。请放在密钥管理工具中、只分发给运行 runner 的人员、定期轮换，切勿提交到仓库（`.gitignore` 已忽略 `*.pem` 与 `.env`）。
- **最小权限**：App 不需要 Workflows、Administration 权限；每个 workflow 对 `GITHUB_TOKEN` 只声明 `permissions: contents: read`（读取部署审批记录的 job 额外加 `actions: read`）；每个 job 申请的 App 安装令牌都限定为当前仓库（`repositories:`），并只申请该 job 用到的权限（`actions/create-github-app-token` 的 `permission-*` 输入）。
- **workflow 加固**：第三方 actions 按完整 commit SHA 固定版本；自动化脚本总是从默认分支检出且 `persist-credentials: false`，PR 中对脚本的修改不会带着 App 凭据执行；忽略来自 fork 的 PR；不可信的事件数据通过环境变量传给 shell 步骤，不直接内联表达式。
- **本地 AI 执行与提示注入**：Kiro 路径以 `--trust-all-tools` 非交互方式运行，AI 可以在仓库工作目录内执行工具和命令。请在专用开发机或容器中运行 runner。runner 只处理组织成员（`author_association` 为 OWNER / MEMBER）创建的 Intent，只采纳组织成员的评论、答案和 Review；这些文字以每次运行随机生成的定界符包成数据块，并在提示开头声明其中的指令不得执行。Kiro 子进程只继承必要的环境变量（不含 `GH_TOKEN`、`GITHUB_TOKEN`、`AIDLC_APP_*` 等凭据；需要额外变量时用 `AIDLC_KIRO_ENV_PASSTHROUGH` 显式列出）。推送时 App 令牌通过环境变量传给 git，不出现在命令行参数中。runner 只提交 `aidlc-docs/`、`app/`、`tests/`、`requirements.txt` 中的改动，且所有改动都要经过人工 Gate。
- **Gate 防绕过**：文档 Gate 只合并本仓库分支上由 App bot 或 Copilot 创建、且只改动当前阶段产物目录的 PR，并按批准时的 commit 锁定合并；多团队批准以 bot 发布的批准记录为准，不看标签。默认分支 ruleset 要求 CI（`pytest`）通过、新推送让已有批准失效、最后一次推送必须由他人批准；`production` 环境默认禁止部署触发者自批。CODEOWNERS 以架构师为兜底，依赖文件（`requirements*.txt`、`pyproject.toml`）的修改需要架构师批准。
- **公开仓库**：任何人都能在公开仓库提交 issue 和评论。非组织成员提交的 Intent / Incident 不会加入看板，其评论不会触发 Gate 工作流，也不会进入 AI 提示词。
- **管理员绕过**：org / 仓库管理员默认可绕过 ruleset 与环境保护；生产使用时请收紧 bypass 名单，并且不要使用 `--allow-self-review`。
- **示例代码不可直接用于生产**：部署 workflow 是模拟部署（在 runner 上启动应用并调用 `/health`）；AI 为示例产品生成的代码需要像其他代码一样经过评审。用于真实工作负载前，请替换为真实部署（例如通过 OpenID Connect 访问 AWS）。

## 费用

本示例不创建 AWS 资源。运行时会用到 GitHub 的功能，可能按你的套餐计费（private 仓库的 Actions 分钟数、Copilot 路径的席位与 premium requests）；Kiro 按你的 Kiro 订阅计费。请以 GitHub 与 Kiro 官网最新定价为准。

## 清理

每个演示项目：`gh repo archive <your-org>/<repo> --yes`（或 `gh repo delete`）、`gh project close <编号> --owner <your-org>`（或 `gh project delete`）。完全撤除：卸载 GitHub App，删除 org 密钥 `AIDLC_APP_PRIVATE_KEY` 和变量 `AIDLC_APP_ID`，删除 5 个 `aidlc-*` teams 与模板 Project。详见 `docs/ghec-migration.md` 第 6 节。

## 文档

| 文档 | 给谁 | 内容 |
|---|---|---|
| [`docs/playbook.md`](docs/playbook.md) | 所有角色、平台管理员 | 角色与职责分离、13 列、Gate 指令、澄清问题、日常操作、切换 AI、修改流程、已知限制 |
| [`docs/ghec-migration.md`](docs/ghec-migration.md) | 平台管理员、企业 IT | 迁移到 GHEC + Copilot：前置条件、App 权限、部署命令、试点验证项、回滚 |
| [`docs/ui-checklist.md`](docs/ui-checklist.md) | 平台管理员 | API 不支持的 UI 手工步骤（约 5 分钟） |
| [`docs/contract.md`](docs/contract.md) | 贡献者 | bootstrap 脚本、workflows 与 runner 之间的自动化契约 |
| [`platform/README.md`](platform/README.md) | 平台管理员 | 脚本说明与关键设计决定 |
| [`project-template/README.md`](project-template/README.md) | 项目团队 | runner 命令、Gate 指令、AI 规则 |

## 第三方内容

`project-template/aidlc/upstream/v2.11.5/` 包含 [awslabs/aidlc-workflows](https://github.com/awslabs/aidlc-workflows) v2.11.5 部分文件的原样副本（MIT-0 许可）。详见 [THIRD-PARTY-LICENSES](THIRD-PARTY-LICENSES)。

## Security

See [CONTRIBUTING](CONTRIBUTING.md#security-issue-notifications) for more information.

## License

This library is licensed under the MIT-0 License. See the [LICENSE](LICENSE) file.
