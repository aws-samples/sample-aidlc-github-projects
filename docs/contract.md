# 自动化契约（Automation contract）

本文档定义平台脚本（`platform/bootstrap/`）、模板仓库中的 GitHub Actions（`project-template/.github/`）与本地 AI runner（`project-template/tools/aidlc.py`）之间共同遵守的约定。修改其中任何一方时，请同步检查另外两方。

配置单一事实来源：`platform/config/aidlc.config.json`（模板仓库内的副本 `.github/aidlc/aidlc.config.json` 由 `platform/bootstrap/sync_config.py` 复制，内容必须完全一致）。

## 仓库与目录

- `platform/` — 平台：config、bootstrap 脚本（在管理员本机运行，不需要推送到 GitHub 也能使用；建议作为内部仓库托管）
- `project-template/` — 模板仓库源码：**单独推送**为 `<your-org>/aidlc-project-template` 并标记为 GitHub template repository；每个新项目仓库由它生成
- 模板仓库内放一份配置副本：`.github/aidlc/aidlc.config.json`

## 运行时约定

- GitHub Free 计划的 org：项目仓库需为 public（Free 计划下 private 仓库不支持 rulesets / environment required reviewers），Project 本身可 private。GitHub Team / Enterprise Cloud 可使用 private 或 internal 仓库。
- 每个项目仓库的 **repo variables**：`AIDLC_PROJECT_OWNER`（org login）、`AIDLC_PROJECT_NUMBER`（Project 编号）、`AIDLC_AI_AGENT`（`Kiro` 或 `Copilot`）
- org 级：variable `AIDLC_APP_ID`、secret `AIDLC_APP_PRIVATE_KEY`（GitHub App `aidlc-bot`，权限：org Projects RW、Members R；repo Contents/Issues/Pull requests RW、Metadata R）。Actions 用 `actions/create-github-app-token`（按 commit SHA 固定版本）（`owner: ${{ github.repository_owner }}`）取令牌；**`GITHUB_TOKEN` 不能访问 org Project**。
- 状态字段名 `Status`，选项名、其他字段名/选项名一律从 config 读取（按 `key` 查 `name`），**代码里不要硬编码选项名**。`waiting_on` / `approver_role` 选项带 `value`，按 value 匹配。
- 标签：Intent 带 `aidlc:intent`，Unit 带 `aidlc:unit`，Incident 带 `aidlc:incident`（Issue 表单自动加；同时设置 Issue Type）。
- 产物目录：`aidlc-docs/intent-<N>/<stage.dir>/`（stage 见 config.stages）。
- 产物 PR：分支 `aidlc/intent-<N>/<stage>`，标签 `aidlc:artifact` + `ai-generated`，PR body 含两行标记：`AIDLC-Intent: #<N>` 与 `AIDLC-Stage: <stage>`。
- 代码 PR：分支 `aidlc/unit-<M>`，标签 `aidlc:code` + `ai-generated`，body 含 `AIDLC-Unit: #<M>` 与 `Closes #<M>`。
- `units.json`（design 阶段产物，机器可读）格式：
  ```json
  {"units":[{"id":"U1","title":"积分累积","description":"...","stories":["US1.1"],"depends_on":[],"bolt":1,"complexity":"M","definition_of_done":["..."]}],
   "bolts":[{"bolt":1,"units":["U1"],"goal":"...","definition_of_done":["..."],"walking_skeleton":true}]}
  ```

## 状态流转（谁负责改看板）

| 事件 | 负责者 | 动作 |
|---|---|---|
| Intent issue 创建（label `aidlc:intent`） | Action `intake.yml` | 加入 Project；Status=intake，Phase=Ideation，Waiting On=Human，Approver Role=business，AI Agent=repo var，Revision=0；评论引导语 |
| Incident issue 创建 | Action `intake.yml` | 加入 Project；Status=operate，Phase=Operation，Waiting On=Human |
| 开发者运行 `python tools/aidlc.py run <N>` | 本地 runner | 开始时 Status=stage.ai_status、Waiting On=AI；AI 生成产物 → push → 建/更新 PR → Status=stage.gate_status、Waiting On=Human（questions.md 有未答问题时=Answers，并加 `needs-answers` 标签）、Approver Role=对应 gate、Artifact=产物目录 URL；在 Intent 上评论摘要 + 问题清单 + PR 链接 |
| Intent 上评论 `/approve` `/changes <原因>` `/reject` `/accept-as-is` `/done` | Action `gate-command.yml` | 见下 |
| 代码 PR opened/reopened/ready_for_review（含 `AIDLC-Unit:`） | Action `code-pr.yml` | Unit：Status=gate_code、Waiting On=Human、Approver=dev_leads |
| 代码 PR review = changes_requested | `code-pr.yml` | Unit：Status=build_ai、Waiting On=AI、Revision+1、Gate Decision=Changes Requested |
| 代码 PR review = approved | `code-pr.yml` | Unit：Gate Decision=Approved |
| 代码 PR merged | `code-pr.yml` | Unit：Status=test、Waiting On=AI；若父 Intent 的全部 Unit 子 issue 都已关闭/有已合并 PR → Intent：Status=test |
| push 到 main（非 `aidlc-docs/**` 变更） | Action `deploy.yml` | job `prepare`：所有 Status=test 的 Intent/Unit → gate_release、Waiting On=Human、Approver=release；job `deploy`（`environment: production`，需 aidlc-release team 审批）：模拟部署（启动 app + 冒烟测试）；job `post`：这些 item → operate（Intent：Waiting On=Human、Approver=business；Unit：done），在 Intent 上评论部署记录 |
| PR 上 CI | Action `ci.yml` | `pytest`（app/ 下） |

### gate-command.yml 规则
- 只处理带 `aidlc:intent` 标签的 issue 上、组织成员（`author_association` 为 OWNER / MEMBER）发布的评论（非 PR 评论）；忽略 bot。
- 读取 Intent 当前 Status；对应 `config.gates[status]`（`operate` 用 `/done`）。当前状态不是 gate → 回复提示。
- 校验评论人属于 `required_teams` 中至少一个 team（`GET /orgs/{org}/teams/{slug}/memberships/{user}`，state=active）；否则回复拒绝说明。
- `/approve`：先找到并校验产物 PR（head 分支 `aidlc/intent-<N>/<stage>`；Copilot 的分支名不可控时按正文标记兜底）：必须来自本仓库分支、作者是本组织的 App bot（`AIDLC_BOT_LOGIN`，由 `create-github-app-token` 的 `app-slug` 输出得到）或 Copilot，且只改动 `aidlc-docs/intent-<N>/<stage dir>/`；不满足则报错不流转。
  - bot 发布批准记录，评论中带隐藏标记 `<!-- aidlc-approval {"gate","teams","revision","sha"} -->`。多团队 Gate 只统计 **该 bot 本身** 发布的、Gate / Revision / 产物 PR head sha 都与当前一致的记录；批准后 PR 有新提交，之前的批准失效，需要重新 `/approve`。`gate:approved:<team>` 标签只用于展示，不参与判断（有 triage 权限的人可以手工加标签）。
  - 所有 required team 都批准 → 通过：回填答案后用 App 令牌 squash merge，并以 `sha` 参数锁定合并的版本（审批时的 head，加上 bot 的答案回填提交）
  - `create_units: true`：读 main 上 `aidlc-docs/intent-<N>/inception/design/units.json`，为每个 unit 建 issue（标题 `[U1] 积分累积`，label `aidlc:unit`，Issue Type `Unit`，body 含描述/故事/DoD/依赖），addSubIssue 挂到 Intent 下，加入 Project：Status=build_ai、Phase=Construction、Waiting On=AI、AI Agent=repo var、Unit ID、Bolt=第 n 个 iteration（按 startDate 排序）
  - Intent：Status=on_approve 状态（及其 phase/waiting_on/approver），Gate Decision=Approved，Revision=0；移除 `gate:approved:*` 标签
  - 回复审计评论：谁、哪个角色、时间、合并的 PR、下一步操作提示（如 `python tools/aidlc.py run <N>`）
- `/changes <原因>`：Status=on_changes、Waiting On=AI、Revision+1、Gate Decision=Changes Requested，清 `gate:approved:*`；回复提示开发者重跑 runner（runner 会读取该原因作为修订意见）
- `/accept-as-is`：仅当 Revision ≥ `accept_as_is_after_revisions` 时等同 approve（Gate Decision=Accepted as-is）
- `/reject`：仅 `allow_reject` 的 gate；Status=done、Gate Decision=Rejected、加 `aidlc:rejected`、关闭 PR 与 issue（not planned）
- `/done`：Status=done、Waiting On=None，关闭 Intent

## 共享代码
- Actions 的 JS 公共库：`.github/aidlc/lib.js`（被 `actions/github-script` 以 `require` 引入）：加载 config、查 Project/字段/选项 ID、按 issue 找/建 project item、按 key 设字段（`setStatus(item, key)` 同时设置该 status 的 phase/waiting_on/approver）、team 校验。
- 本地 runner：`tools/aidlc.py`（Python 3.11+ 标准库，调用 `gh` 与 `kiro-cli`），内含同等的 Project 字段操作。
