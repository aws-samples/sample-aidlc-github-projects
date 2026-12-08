# AI-DLC × GitHub 落地手册（Playbook）

> 适用对象：业务发起人、PO、架构师、开发负责人、发布负责人、平台管理员
> 基线：AI-DLC 方法论（Ideation → Inception → Construction → Operation），关键节点按 `awslabs/aidlc-workflows` v2.11.5
> 配置单一事实来源：[`platform/config/aidlc.config.json`](../platform/config/aidlc.config.json)（看板列、字段、视图、Gate 规则都由它定义）
> 本手册已按一个 GitHub Free 沙箱 org 中端到端实跑（下文称“参考运行”）的结果更新。文中出现的 issue / PR 编号均指参考运行中的编号，仅作示例。实跑中发现并修复的问题见第 10 节。
> 目录约定：下文的 `bootstrap/...`、`config/...`、`env/...` 命令在本 sample 仓库的 `platform/` 目录下执行；`tools/...` 命令在项目仓库（由 `project-template/` 生成）中执行。
> 相关文档：[演示剧本](demo-runbook.md) · [UI 手工步骤清单](ui-checklist.md) · [迁移到企业 GHEC](ghec-migration.md)

---

## 1. 核心理念（一页看懂）

| 原则 | 落地方式 |
|---|---|
| 一张板，两种人 | 业务看「① 业务全景」「③ 我的待审批」；开发看「② AI-DLC 流程板」「④ Bolt 看板」 |
| AI 执行与人工 Gate 交替 | 看板列 🤖 = AI 在干活，👤 = 等某个角色拍板 |
| AI 产出、人审批（职责分离） | AI 的 commit、PR、评论、看板更新都以 GitHub App bot 身份署名；审批只能由对应 team 的人完成；业务侧和工程侧的 Gate 由不同的人承担 |
| Gate 可审计、可强制 | 审批不靠拖卡片（看板拖动没有权限控制），而是靠 **评论指令 / PR Review / 环境审批**，并校验审批人所在 team |
| 产物即代码 | AI 生成的文档全部以 PR 形式进入 `aidlc-docs/intent-<N>/...`，天然留痕 |
| 先提问，再假设 | AI 把不确定的地方写成 `questions.md` 中的选择题；答案在整个 Intent 内累积，Gate 通过时写回产物（第 5 节） |
| 看板由自动化驱动 | 卡片状态全部由 GitHub Actions 和 runner 按配置流转；**请不要手工拖动卡片**，Project 内置 workflows 已全部关闭 |
| 平台自身也走同一套规则 | 对 runner、Actions、AI 规则的修改，同样以 PR 形式提交、由架构师 Review（第 8.2 节） |

---

## 2. 角色与团队

| 角色 | GitHub Team | 负责的 Gate | 怎么审批 | 示例成员（`env/members.example.json`） |
|---|---|---|---|---|
| 业务发起人 | `aidlc-business` | 👤 Go/No-Go、📈 运行反馈（验收） | Intent 上评论 `/approve` `/reject` `/changes`、`/done` | `<business-user>` |
| PO | `aidlc-po` | 👤 需求评审、👤 设计&Bolt评审（与架构师共同） | Intent 上评论 `/approve` `/changes` | `<business-user>` |
| 架构师 | `aidlc-architects` | 👤 设计&Bolt评审（与 PO 共同）；`.github/` 下平台变更的 Code Owner | Intent 上评论 `/approve` `/changes`；平台 PR 做 PR Review | `<engineering-user>` |
| 开发负责人 | `aidlc-dev-leads` | 👤 代码评审 | 对 AI 代码 PR 做 **PR Review**（Approve / Request changes） | `<engineering-user>` |
| 发布负责人 | `aidlc-release` | 👤 上线审批 | 在 Actions 中审批 `production` 环境部署 | `<engineering-user>` |
| AI | GitHub App（例如 `aidlc-bot-<your-org>[bot]`） | 不审批 | 生成产物和代码、开 PR、评论、更新看板；文档 Gate 通过后合并产物 PR | — |

**职责分离（示例成员文件即按此配置，见 `platform/env/members.example.json`）**：同一个人不同时承担业务侧（业务发起人/PO）和工程侧（架构师/开发负责人/发布负责人）的 Gate。因此「设计&Bolt评审」需要架构师和 PO **两个人分别** `/approve` 才会通过。参考运行中，架构师先 `/approve` 时 bot 回复“已记录架构师的批准，还需要 PO 批准”，PO 批准后才放行。

所有 AI-DLC teams 对项目仓库都是 **write（push）** 权限：CODEOWNERS 指定的 team 必须有写权限，其 Review 才会被识别为代码所有者审查（业务/PO 也会被自动请求审阅 `aidlc-docs/` 下的产物 PR）。

### 2.1 三类审批（这是有意的设计）

| Gate 类型 | 审批动作 | 谁来合并 | 为什么 |
|---|---|---|---|
| **文档 Gate**（Go/No-Go、需求评审、设计&Bolt评审） | 角色 team 成员在 **Intent issue** 上评论 `/approve` | GitHub App 自动 squash merge 产物 PR | 业务人员不需要懂 PR；评论指令由 `gate-command.yml` 校验评论人是否属于对应 team，并留下审计评论 |
| **代码 Gate** | 开发负责人对代码 PR 做 **PR Review → Approve** | 开发负责人点 Merge | 分支规则要求所有 PR 至少 1 个批准（含 Code Owners）；AI 的 PR 由 bot 署名，人可以批准 |
| **上线 Gate** | 发布负责人在 Actions 中 **Review deployments → Approve** | — | `production` 环境的 required reviewers = `aidlc-release` |

> 默认分支 ruleset（`aidlc-default-branch`）要求**所有 PR 至少 1 个批准（含 Code Owners）**、禁止 force push 与删除。**当前没有把 CI 设为必需检查**，企业环境建议补上（见 `ghec-migration.md` 第 3.7 节）。
> 由于文档 Gate 的审批发生在 Intent 评论里（而不是 PR Review），GitHub App 被加为 ruleset 的 **bypass actor（仅限合并 PR 时）**，这样 `/approve` 后它才能合并产物 PR。App 不能直接 push 到默认分支。

### 2.2 为什么 AI 必须用 bot 身份

- GitHub 不允许 PR 作者批准自己的 PR。如果 AI 用开发者本人的令牌开 PR，这个开发者就无法做代码 Review。
- runner 配置了 App 凭据（`tools/.env` 中的 `AIDLC_APP_ID`、`AIDLC_APP_KEY_FILE`）后，会用 App 安装令牌以 `<app-slug>[bot]` 的身份 commit、push、开 PR、评论和更新看板；commit 的作者也是 bot。参考运行中所有 AI 产物和代码 PR 的作者都是 `aidlc-bot-<your-org>[bot]`。
- 不配置 App 时 runner 会退回使用本人令牌，并给出警告。
- 企业环境使用 Copilot 时，文档和代码 PR 的作者是 Copilot；评论、看板更新、合并产物 PR 仍由企业自己的 App 完成。

---

## 3. 看板 13 列：谁在干活、怎么往下走

（列名来自 `config.statuses`；括号内为配置 key）

| # | 列 | 执行者 | 本列做什么 | 如何进入下一列 |
|---|---|---|---|---|
| 1 | 💡 意图池（intake） | 业务发起人 | 用 Issue 表单提交 Intent | 开发者运行 `python3 tools/aidlc.py run <N>` |
| 2 | 🤖 立项分析（ideation_ai） | AI | 意图捕获、范围定义、草图（1.1–1.6） | AI 提交产物 PR 后自动进入 3 |
| 3 | 👤 Go/No-Go（gate_go） | **业务发起人** | 阅读 initiative-brief 等产物，回答问题 | `/approve` → 4；`/changes <原因>` → 2；`/reject` → 13 |
| 4 | 🤖 需求拆解（req_ai） | AI | 需求分析 + User Stories（2.3–2.4），可能提出澄清问题 | 产物 PR 就绪 → 5（有未答问题时 Waiting On = ❓ Answers） |
| 5 | 👤 需求评审（gate_req） | **PO** | 评审需求与故事 | `/approve` → 6；`/changes <原因>` → 4 |
| 6 | 🤖 设计与拆分（design_ai） | AI | 领域设计、Unit 拆分、Bolt 计划（2.6–2.9） | 产物 PR 就绪 → 7 |
| 7 | 👤 设计&Bolt评审（gate_design） | **架构师 + PO** | 评审设计与 Bolt 计划 | 两个角色都 `/approve` → 8，并**自动创建 Unit 子 issue、设置 Bolt**（合并前会校验 `units.json`） |
| 8 | 🤖 Bolt构建中（build_ai） | AI | 按 Unit 生成代码与测试（3.1–3.5） | AI 开代码 PR → 9 |
| 9 | 👤 代码评审（gate_code） | **开发负责人** | Review AI 生成的 PR | PR Approve + Merge → 10（CI 在每个 PR 上运行，建议设为必需检查）；Request changes → 8（Revision +1） |
| 10 | 🧪 构建测试（test） | CI | 构建与测试（3.6–3.7） | 合并到 main 触发 `deploy.yml` → 11 |
| 11 | 👤 上线审批（gate_release） | **发布负责人** | 审批 production 部署 | 环境审批通过并部署成功 → 12；被拒绝或失败 → 回到 10 |
| 12 | 📈 运行反馈（operate） | 业务 + 运维 | 运行、验收、反馈新需求 | 业务 `/done` → 13；问题提 Incident，形成新 Intent |
| 13 | ✅ 完成（done） | — | 结束 | — |

补充说明：
- **Unit 和 Intent 分别流转**。Unit 上线后直接进入 ✅ 完成；Intent 要等它下面的全部 Unit 完成，才进入 🧪 构建测试 → 👤 上线审批 → 📈 运行反馈。例如参考运行中 U1 已完成、U2–U5 未开始，所以 Intent #1 仍停在「🤖 Bolt构建中」。
- **不会产生“空上线审批”**：只修改 `aidlc-docs/**` 的推送不触发 `deploy.yml`；没有处于「🧪 构建测试」的卡片时（例如平台自身的 chore PR），跳过 production 审批；仓库刚由模板生成、bootstrap 还没写入仓库变量时，也直接跳过。
- 代码评审中发现、但不阻塞本次合并的问题，登记为 Task（Issue Type = Task），挂到 Intent 下跟踪。参考运行中 U1 Review 发现的“模拟鉴权不能用于生产”就登记为一个 Task。

辅助字段：`Waiting On`（🤖 AI / 👤 Human / ❓ Answers / —）、`Approver Role`、`Gate Decision`、`Revision #`、`Artifact`（产物目录链接）、`Bolt`（3 天一个迭代）、`Unit ID`、`AI Agent`、`Target Date`（intake 从表单的“约束与截止日期”中识别 `YYYY-MM-DD`）、`Business Value`（来自表单的优先级）。

---

## 4. Gate 指令（在 Intent issue 下评论）

| 指令 | 何时可用 | 效果 |
|---|---|---|
| `/approve` | 当前列是 👤 文档 Gate，且你属于该 Gate 的 team | 给你所属的 team 打 `gate:approved:<team>` 标签；所有要求的 team 都批准后：把 issue 评论中的答案写回产物 PR 的 `questions.md`（第 5 节）→ 合并产物 PR → Intent 进入下一列、Gate Decision = Approved、Revision 归零。设计 Gate 通过时自动创建 Unit |
| `/changes <原因>` | 同上 | 退回上一个 🤖 列，Revision +1，Gate Decision = Changes Requested；开发者重跑 runner，AI 会读取你写的原因 |
| `/accept-as-is` | Revision ≥ 3（`accept_as_is_after_revisions`） | 等同 `/approve`，Gate Decision = Accepted as-is（对齐 v2 规则：反复修改 3 次后可接受现状） |
| `/reject` | 仅 Go/No-Go | Intent → ✅ 完成，Gate Decision = Rejected，加 `aidlc:rejected`，关闭 PR 与 issue |
| `/done` | 📈 运行反馈 | Intent → ✅ 完成并关闭 |

- 非对应 team 成员的指令会被拒绝，bot 会回复需要哪个 team；不在 Gate 列时 bot 会回复当前状态和可用的审批节点。
- 指令必须写在评论的**开头**，同一 issue 上的指令按顺序排队执行。
- 产物 PR 的查找顺序：先按分支名 `aidlc/intent-<N>/<stage>`；找不到时按 PR 描述中的 `AIDLC-Intent: #<N>` 和 `AIDLC-Stage: <stage>` 标记查找（Copilot 的分支名是 `copilot/...`，靠这个兜底）。

---

## 5. 澄清问题与答案台账

AI 在每个文档阶段生成 `questions.md`（AI-DLC 格式：选择题 + `X. Other` + `[Answer]:`，标题标注由哪个角色回答，如 `## Q12. [PO] …`）。有未回答的问题时，看板 *Waiting On* 显示 **❓ Answers**，Intent 带 `needs-answers` 标签。

**怎么回答**（任选其一）：
- 在 Intent 下评论，一行一个：`Q12: A`，或 `Q13: X（按实付金额计算，向下取整）`。可以在同一条评论里回答多题，不同角色各自回答自己的问题。
- 在产物 PR 中直接编辑 `questions.md` 的 `[Answer]:`。

**回答之后怎么办**：
- 答案会**改变产物结论**时（例如范围变化），评论 `/changes 已回答问题，请据此修订`，让 AI 重新生成。参考运行中业务方回答 Q1–Q9 后 `/changes`，AI 修订后把建议从“有条件 Go”改为“建议 Go”，并通过矛盾检测追加了 Q10、Q11。
- 答案只是**确认 AI 的推荐选项**时，可以直接 `/approve`：Gate 通过时会把答案写回 `questions.md` 再合并，下一阶段的 AI 也会读到这些答案。

**规则（已在参考运行中验证）**：

| 规则 | 实现方式 |
|---|---|
| 问题编号在**整个 Intent 内全局唯一**（立项 Q1–Q11 → 需求 Q12–Q17 → 设计 Q18–Q23） | 由 AI 规则约束（`aidlc/rules/aidlc-core.md`、`tools/prompts/_questions-format.md`）：下一阶段从上游最大编号 +1 开始；修订时不重排、不重编号、不删除。runner 不做硬校验，评审时留意编号是否连续 |
| 答案**跨阶段累积**：之前任何阶段在 issue 评论中给出的答案，后续每个阶段的 AI 都会收到；同一题以最后一次回答为准 | runner `collect_answers` 读取 issue 全部历史评论（忽略 bot 评论） |
| Gate 通过时**写回答案**：把评论中的 `Qn: X` 写入产物 PR 的 `questions.md` 中对应的空 `[Answer]:`，并注明“来自 issue 评论 @某人”，然后再合并 | `gate-command.js` `backfillAnswers`：只填写空的 `[Answer]:`，不覆盖已有内容；写回后本阶段问题全部答完时，移除 `needs-answers` 标签 |
| 仍有未答问题时允许通过 Gate | bot 的审计评论会提示“仍带有 `needs-answers` 标签”；AI 在下游按推荐选项处理，并在产物中标注 `[假设]` |

---

## 6. 日常操作

### 6.1 新建一个项目（一条命令）

前提（平台管理员一次性完成，见第 9 节）：org 已初始化、GitHub App 已配置。

```bash
cd platform                                              # 本 sample 仓库中的平台目录
gh auth refresh -h github.com -s project,admin:org      # 首次需要

# 先演练，确认计划
python3 bootstrap/new_project.py --org <ORG> --repo loyalty-points --title "会员积分系统" --dry-run
# 真正执行（参考运行实测约 1 分钟）
python3 bootstrap/new_project.py --org <ORG> --repo loyalty-points --title "会员积分系统"
```

脚本会：

1. 从模板仓库 `<ORG>/aidlc-project-template`（即本 sample 的 `project-template/` 单独推送后的仓库，见第 9 节）创建仓库（默认 public；GitHub Free 下 private 仓库不支持 rulesets/环境审批；GHEC 用 `--visibility private`）
2. 复制模板 Project「AI-DLC 项目模板」（字段、视图一并带上；不含 draft issues），Bolt 迭代重置为从今天开始；模板不存在时按 config 直接创建
3. 删除已启用的 Project 内置 workflows（状态由 Actions 统一管理）
4. 关联 Project 与仓库；设置仓库变量 `AIDLC_PROJECT_OWNER` / `AIDLC_PROJECT_NUMBER` / `AIDLC_AI_AGENT`
5. 创建/更新标签；授予 5 个 AI-DLC teams push 权限，并设为 Project 协作者
6. 创建 `production` 环境（审批人 = `aidlc-release`）与默认分支 ruleset（App 作为 bypass，仅限合并 PR）
7. 检查 org 级 `AIDLC_APP_ID` / `AIDLC_APP_PRIVATE_KEY` 与 App 安装范围
8. 自动把 `.github/CODEOWNERS` 中的占位 org `your-org` 替换为实际 org

脚本可重复执行：已存在的资源会跳过或按 config 补齐，适合修复“半途失败”的情况。写操作不会自动重试（避免超时后重复创建资源）；复制 Project 超时时，会先按标题检查是否其实已经复制成功。

常用参数：`--ai-agent Copilot`、`--visibility private`（GHEC）、`--allow-self-review`（仅测试环境：允许部署触发者自批，默认禁止）、`--app-id <N>`、`--start-date 2026-12-08`。

创建后按 [`ui-checklist.md`](ui-checklist.md) 第 5 节抽查一遍。

### 6.2 推进一个 Intent（runner 命令）

```bash
# 业务提交 Intent：仓库 → Issues → New issue → 「Intent」表单
# 开发者在本地仓库目录（已 source tools/.env 加载 App 凭据）：
python3 tools/aidlc.py status <N>          # 看卡片字段，以及下一步该谁做什么
python3 tools/aidlc.py run <N>             # 按 Intent 当前状态执行下一个 AI 阶段（立项 / 需求 / 设计）
python3 tools/aidlc.py run <Unit 编号>      # 为一个 Unit 生成代码 + 测试 + PR
python3 tools/aidlc.py run <N> --dry-run   # 只打印 prompt 和计划执行的操作
```

`run` 在 Gate 状态下不会调用 AI，只会提示该谁审批、用什么指令。`/changes` 之后重新运行 `run`：runner 会把修改意见、issue 中的全部答案（代码阶段还包括 PR Review 意见）交给 AI，在原分支和原 PR 上继续修订。

### 6.3 手动推送模式（有 pre-push 合规检查的环境）

有些企业环境在 `git push` 前会执行合规检查，或者要求人工确认每次推送。这时使用手动推送模式：

```bash
python3 tools/aidlc.py run <N> --manual-push     # 或 export AIDLC_PUSH_MODE=manual
# runner 生成产物并以 bot 身份 commit，但不 push，最后打印需要执行的命令，例如：
git push -u origin aidlc/intent-<N>/<stage>      # 由人执行，经过本机的合规检查
python3 tools/aidlc.py publish <N>               # 继续：开/更新 PR、推进看板、在 Intent 上评论
```

`run` 和 `publish` 之间的状态保存在 `.git/aidlc-pending-<N>.json` 中。

---

## 7. 切换 AI：Kiro → Copilot

看板与流程与 AI 工具无关，切换只改“谁来生成产物/代码”。完整的企业环境步骤见 [`ghec-migration.md`](ghec-migration.md)。

| 步骤 | 命令 / 操作 |
|---|---|
| 1. 新项目直接用 Copilot | `python3 bootstrap/new_project.py ... --ai-agent Copilot` |
| 2. 已有项目切换 | `gh variable set AIDLC_AI_AGENT --repo <ORG>/<REPO> --body Copilot`（新建卡片的 `AI Agent` 字段随之变为 Copilot）；也可以单次用 `--agent copilot` |
| 3. 文档阶段 | `python3 tools/aidlc.py run <N>`：runner 在 Intent 上贴出完整的阶段任务说明（含 PR 中必须包含的 `AIDLC-Intent` / `AIDLC-Stage` 标记行），再把 issue 指派给 `@copilot`。Copilot 开好 PR 后运行 `python3 tools/aidlc.py finalize <N>`，补标记和标签、校验必需文件、推进到 Gate |
| 4. 代码阶段 | `python3 tools/aidlc.py run <Unit 编号>`：同样贴出任务说明（要求 PR 包含 `AIDLC-Unit: #M` 和 `Closes #M`）并指派 Copilot；Copilot 开 PR 后由 `code-pr.yml` 自动推进到「👤 代码评审」。**不要直接在 issue 侧栏指派 Copilot**，否则 Copilot 拿不到任务说明和标记行，自动化无法识别它的 PR |
| 5. AI 代码初审 | 在 ruleset 中开启 “Automatically request Copilot code review”；人工批准仍是代码 Gate |
| 6. AI 规则 | Kiro 读取 `.kiro/steering/`；Copilot 读取 `.github/copilot-instructions.md` 与 `AGENTS.md`（由 `tools/sync_ai_rules.py` 从同一来源生成） |

注意：
- 前提是 GHEC + Copilot Business/Enterprise，org 策略已对相关成员开启 Copilot cloud agent；指派 Copilot 使用的是运行 runner 的人的令牌和 Copilot 席位。
- Copilot 打开的 PR 触发的 Actions，默认需要有写权限的人点 “Approve and run workflows”。
- Copilot cloud agent 看不到指派之后新增的 issue 评论；根据 GitHub 文档，请求 Copilot 创建 PR 的人不能批准该 PR。这两点会影响修订轮次和代码 Review 的人员安排，需要在试点中验证（见 `ghec-migration.md` 第 5 节）。

---

## 8. 修改流程与平台

### 8.1 改配置 → 同步

所有列、字段、选项、视图、Gate 规则都在 `config/aidlc.config.json`。

```bash
# 1. 编辑配置（例如给 Approver Role 加一个“安全官”选项、给 gate 加一个 required team）
vim config/aidlc.config.json

# 2. 校验并同步到模板仓库（.github/aidlc/aidlc.config.json）
python3 bootstrap/sync_config.py                 # 默认写入 ../project-template；校验失败会列出原因，不会写入

# 3. 让看板对齐配置
python3 bootstrap/setup_org.py --org <ORG>                 # 更新模板 Project（新建的项目会继承）
python3 bootstrap/new_project.py --org <ORG> --repo <已有仓库> --title "<已有 Project 标题>"   # 对齐已有项目

# 4. 已有项目仓库的配置副本：用 --target 指向该仓库的本地克隆，然后按 8.2 开 PR
python3 bootstrap/sync_config.py --target ~/src/<已有仓库>
```

规则：
- 脚本只“补齐”，默认**不删除**线上多出的选项（删除会清空卡片上的值）；确需删除加 `--prune-options`。
- **改名 = 新增一个选项**：旧名会被保留，卡片仍停在旧选项上，需要手工迁移后再 `--prune-options`。
- 视图已存在时不会被修改（API 不支持修改分组/看板列）：在 UI 调整，或删除该视图后重跑脚本。
- 在 UI 里改了看板？用导出脚本把改动抓回来：
  `python3 bootstrap/export_project.py --org <ORG> --number <N> --compare`
- 新增一个全新的 AI 阶段（新的产物类型），除了配置还需要在模板仓库 `tools/prompts/` 中补充 prompt 模板。

### 8.2 平台自身的变更也走 PR

对 runner（`tools/`）、Actions（`.github/workflows/`、`.github/aidlc/`）、AI 规则（`aidlc/rules/` 及生成的 `AGENTS.md` 等）的修改，和业务需求一样要经过评审：

1. 先在 `project-template/` 中修改并提交，再同步到已推送的模板仓库 `<ORG>/aidlc-project-template`（新项目从这里继承）。修改 AI 规则后运行 `python3 tools/sync_ai_rules.py`，并用 `--check` 确认生成文件是最新的。
2. 已有项目仓库：建分支 `chore/platform-<主题>`，带入同样的改动，开 PR，PR 描述写清楚“变更 / 审核清单（Gate 语义是否改变）”。
3. `.github/` 的 Code Owner 是架构师（CODEOWNERS），所以这类 PR 必须由架构师 Review 批准后才能合并。
4. 参考运行中的两次平台变更就是这样合并的：一次是 runner 手动推送模式、跨阶段答案传递、问题全局编号；另一次是 Gate 回写答案、跳过空上线、Actions 升级到 Node 24。两个 PR 都由 bot 打开，架构师 Review 后合并。合并平台 PR 不会触发上线审批（见第 3 节补充说明）。

> 说明：参考运行中平台仓库和模板仓库本身没有配置 ruleset，修改是直接提交的。生产环境建议给这两个仓库也加上“至少 1 个批准”的 ruleset，并把架构师设为 Code Owner。

---

## 9. 平台管理员：一次性初始化与 UI 手工步骤

```bash
gh auth refresh -h github.com -s project,admin:org
# 0) 把 project-template/ 单独推送为模板仓库 <ORG>/aidlc-project-template（必须在 setup_org.py 之前）：
bash bootstrap/publish_template.sh <ORG>          # 只打印要执行的命令，不做任何修改
cp env/members.example.json env/<你的成员文件>.json # 把占位 login 换成真实 GitHub 用户名
python3 bootstrap/setup_org.py --org <ORG> --members-file env/<你的成员文件>.json --dry-run
python3 bootstrap/setup_org.py --org <ORG> --members-file env/<你的成员文件>.json
# 创建 GitHub App 后：
python3 bootstrap/setup_app_secrets.py --org <ORG> --app-id <APP_ID> --key-file <私钥.pem>
```

成员文件格式：`{"teams": {"business": ["user1"], "po": [...], "architects": [...], "dev_leads": [...], "release": [...]}}`。
注意：GitHub 创建 team 时会把执行者自动加为 maintainer；提供成员文件时，脚本会把**未列出的执行者移出**（保证职责分离，`--keep-creator-in-teams` 可保留）。

### 9.1 API 不支持、需要在 UI 完成的步骤

完整的点击路径见 [`ui-checklist.md`](ui-checklist.md)（约 5 分钟），要点：
- 组织设置：把「AI-DLC 项目模板」设为推荐模板；确认 Issue Types 已启用；确认被邀请成员已接受邀请（pending 状态下 `/approve` 会被拒绝）。
- 视图细节：② 流程板 Slice by = AI-DLC Phase、👤 列可设 Column limit；③ 我的待审批 Slice by = Status；④ Bolt 看板可追加 `bolt:@current`；① 业务全景 Roadmap 的 Date fields = Target Date、Zoom = Quarter；每个视图修改后点 “Save changes”。
- 确认 Project 内置 workflows 全部关闭。原因：例如 “Item closed → Done” 会在 Unit 因 `Closes #M` 关闭时把卡片直接改成 ✅ 完成，跳过 🧪 构建测试 与 👤 上线审批。

### 9.2 GitHub App（创建一次）

1. Org Settings → Developer settings → GitHub Apps → New GitHub App。名称全局唯一，例如 `aidlc-bot-<org>`；Webhook 取消勾选 Active
2. 权限：Organization → Projects: Read & write、Members: Read；Repository → Contents / Issues / Pull requests: Read & write、Metadata: Read（不需要 Workflows 权限）
3. 生成私钥（.pem），记下 App ID；Install App → 选择 org → **All repositories**
4. 运行 `setup_app_secrets.py`（设置 org 变量 `AIDLC_APP_ID`、密钥 `AIDLC_APP_PRIVATE_KEY`，visibility = all）
5. 开发者本机：`cp tools/.env.example tools/.env`，填写 `AIDLC_APP_ID` 与 `AIDLC_APP_KEY_FILE`（私钥放在仓库之外；`.env` 和 `*.pem` 已在 `.gitignore` 中）
6. 若项目仓库在 App 配置之前创建：重跑 `new_project.py`，以便把 App 加入 ruleset bypass

---

## 10. 参考运行中发现并修复的问题

| # | 现象 | 原因 | 修复 | 位置 |
|---|---|---|---|---|
| 1 | 新建项目时出现两个同名 Project | 复制 Project 的请求超时，但服务端其实已完成，脚本自动重试又复制了一次 | 写操作不再自动重试；复制超时后先按标题查找 | `platform/bootstrap/gh.py`、`project_ops.py` |
| 2 | 在上一个 Gate 回答的问题（Q10/Q11），下一阶段 AI 仍当作待定 | runner 只读取本阶段的评论 | 读取 issue 全部历史中的答案，交给每个阶段 | runner `collect_answers` |
| 3 | 不同阶段都有 Q1，`Q1: A` 有歧义 | 每个阶段从 Q1 重新编号 | 问题编号在 Intent 内全局唯一 | AI 规则与问题格式 |
| 4 | 合并进 main 的 `questions.md` 中 `[Answer]:` 是空的 | 人在 issue 评论里回答，没有写回文件 | Gate 通过时写回答案再合并；问题全部答完时移除 `needs-answers` | `gate-command.js` |
| 5 | 合并平台 chore PR 也弹出 production 上线审批 | `deploy.yml` 在任何非文档推送时都进入审批 | 没有处于「🧪 构建测试」的卡片时跳过审批 | `deploy.yml` |
| 6 | 仓库由模板生成后的首次提交，部署流程报错 | 此时 bootstrap 还没写入仓库变量 | 仓库变量缺失时跳过 | `deploy.yml` |
| 7 | 本机有 pre-push 合规检查时 runner 无法自动推送 | runner 默认直接 push | 增加手动推送模式（`--manual-push` + `publish`） | runner |


---

## 11. 已知限制（GitHub 平台层面）

| 限制 | 影响 / 对策 |
|---|---|
| 看板拖动没有权限控制 | 任何有写权限的人都能拖卡片；真正的审批靠评论指令 + team 校验、PR Review、环境审批。请勿手工拖动 |
| 内置 workflows 不能用 API 创建/配置（只能删除） | 本方案关闭全部内置 workflows，状态由 Actions 管理 |
| View API 不全：无 slice by / field sum / column limit；已存在视图的分组/列不能用 API 修改 | 在模板 Project 里用 UI 调好，新项目通过复制继承 |
| 复制 Project 不带 items、协作者、仓库链接；auto-add 不复制 | 脚本重新关联仓库、设置协作者；卡片由 intake.yml 加入 |
| 单选选项“整体覆盖”：不带原 id 会清空卡片上的值 | 脚本更新时总是带上原选项 id；默认不删除旧选项 |
| `GITHUB_TOKEN` 不能访问 org Project | Actions 使用 GitHub App 令牌（`actions/create-github-app-token`） |
| Actions 不能被看板卡片移动触发（`projects_v2_item` 不是 Actions 事件） | 状态变化统一由 issue/PR/评论事件驱动 |
| Free 计划 private 仓库不支持 rulesets / 环境 required reviewers | Free 计划下用 public 仓库；GitHub Team / GHEC 可用 private |
| 环境 required reviewers 任意 1 人批准即可；最多 6 个用户/team；管理员默认可绕过 | 发布审批由 `aidlc-release` 任一成员完成；默认禁止部署触发者自批（`--allow-self-review` 仅用于测试），企业环境还应收紧管理员绕过 |
| 限额：每个 Project 50 个字段（含内置）、单选 50 个选项、50,000 个 item（含归档）；org Issue Types 最多 25 个；每个父 issue 最多 100 个子 issue | `sync_config.py` 会校验字段/选项数量 |
| AI-DLC teams 是 org 级共享的 | 同一 org 内所有项目使用同一组审批 team；不同事业部需要不同审批人时，按事业部拆 org，或扩展配置为按项目指定 team（需改造） |
| 问题编号全局唯一依赖 AI 遵守规则 | runner 不做硬校验；评审时留意 |
| Copilot 指派 / agent tasks API、Issue forms 等部分能力仍为 public preview；Copilot 审批默认不计入必需批准 | 人工审批作为 Gate；演示时说明 |
| GitHub Models 已于 2026-07-30 退役 | 不使用 `models: read`；AI 由本地 Kiro CLI 或 Copilot 提供 |
| GHEC 为海外 SaaS（Copilot 运行环境、GitHub 托管 runner 均在海外） | 需部署到 AWS 中国区时评估网络与合规，可用自建 runner |
