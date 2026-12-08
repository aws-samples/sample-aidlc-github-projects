# UI 手工步骤清单（约 5 分钟）

> 以下设置 GitHub API 不支持，需要在网页上手工完成。`setup_org.py` 执行结束时也会打印同样的清单。
> **只需要在模板 Project「AI-DLC 项目模板」上做一次**：`new_project.py` 通过复制模板来创建新项目，视图配置会随之带过去。新项目创建后按第 5 节抽查即可。
> GitHub 的界面文字偶尔会调整，如果菜单名称与本文略有不同，以页面实际显示为准。

常用地址（`<ORG>` 换成你的 org，`<N>` 换成 `setup_org.py` 输出的模板 Project 编号）：
- 模板 Project：`https://github.com/orgs/<ORG>/projects/<N>`
- org 设置：`https://github.com/organizations/<ORG>/settings`

术语：**视图菜单** = 视图标签（如「② AI-DLC 流程板」）右侧的 ▾ 下拉箭头。视图修改后标签上会出现一个圆点，需要在视图菜单中点 **Save changes**，否则只有你自己能看到修改。

---

## 1. 组织设置（约 1 分钟，org owner 操作）

- [ ] **把模板 Project 设为推荐模板**
  org 主页 → **Settings** → 左侧 *Code, planning, and automation* 下的 **Projects**（或直接打开 `https://github.com/organizations/<ORG>/settings/projects`）→ *Templates* / *Recommended templates* 区域 → 选择「AI-DLC 项目模板」→ 保存。最多可以推荐 6 个模板。
  效果：org 成员新建 Project 时，模板会出现在首选位置。

- [ ] **确认 Issue Types 已启用**
  **Settings** → **Planning** → **Issue types**（`https://github.com/organizations/<ORG>/settings/issue-types`）→ 确认 `Intent`、`Unit`、`Task`、`Bug`、`Incident` 都在列表中且处于启用状态。如果 `setup_org.py` 提示 Issue Types API 不可用，在这里点 **Create new type** 手工创建（名称必须与配置一致）。

- [ ] **确认被邀请的成员都已接受 org 邀请**
  **People** → **Invitations**（或 *Pending invitations*）列表应为空。成员在接受邀请之前处于 pending 状态，此时他们的 `/approve` 会被拒绝。

## 2. 模板 Project 的视图细节（约 3 分钟）

打开模板 Project，逐个视图操作：

- [ ] **② AI-DLC 流程板**（Board）
  1. 视图菜单 → **Slice by** → 选择 `AI-DLC Phase`（左侧出现按阶段切片的面板）。
  2. 视图菜单 → **Field sum** → 关闭（列头不显示数字合计）。
  3. 列限制（可选）：在 👤 开头的列（如「👤 Go/No-Go」）列头点 **⋯** → **Set limit** → 输入如 `5`。列限制只做提示，不会阻止卡片进入。
  4. 字段可见性：视图菜单 → **Fields**，确认勾选了 `Waiting On`、`AI Agent`、`Approver Role`、`Unit ID`、`Bolt`、`Sub-issues progress`。
  5. 视图菜单 → **Save changes**。

- [ ] **③ 我的待审批**（Table）
  1. 视图菜单 → **Slice by** → `Status`（审批人可以按 Gate 快速切换）。
  2. 确认 **Group by** 为 `Approver Role`，过滤器为 `waiting-on:"👤 Human"`。
  3. 表头右侧 **+** → 确认显示 `Status`、`Approver Role`、`Revision #`、`Artifact`、`Linked pull requests` 列。
  4. **Save changes**。

- [ ] **④ Bolt 看板**（Board）
  1. 确认列为 `Status`、**Group by** 为 `Bolt`。
  2. 只想看当前 Bolt 时（可选）：在过滤框中追加 `bolt:@current`。
  3. 视图菜单 → **Slice by** → `Unit ID`（可选）。
  4. **Save changes**。

- [ ] **① 业务全景**（Roadmap）
  1. 视图菜单 → **Date fields** → *Start date* 和 *Target date* 都选 `Target Date`（每个 Intent 在时间轴上显示为截止日期上的一个点）。
  2. 视图右上角的缩放选项 → **Quarter**。
  3. 确认 **Group by** 为 `AI-DLC Phase`，过滤器为 `label:aidlc:intent`。
  4. **Save changes**。

- [ ] **⑤ 运行与反馈**（Table）：确认过滤器为 `ai-dlc-phase:Operation`，显示 `Status`、`Labels`、`Assignees` 列。

- [ ] 如果视图列表中还有默认的 **View 1**：视图菜单 → **Delete view**。

## 3. 确认内置 workflows 已全部关闭（约 1 分钟）

看板状态统一由 GitHub Actions 管理，Project 自带的 workflows 必须全部关闭。例如 “Item closed → Done” 会在 Unit 因 `Closes #M` 关闭时把卡片直接改成「✅ 完成」，跳过「🧪 构建测试」和「👤 上线审批」。

- [ ] **UI 检查**：Project 右上角 **⋯** → **Workflows** → 左侧列表中每一项（Item closed、Pull request merged、Pull request linked to issue、Item added to project、Auto-close issue，以及可能出现的 Item reopened、Auto-add to project、Auto-archive items、Code changes requested、Code review approved）都应显示为 **Off**。如有 **On**：点开 → 右上角 **Edit** → 切换为 Off → **Save and turn on/off**。
  - 特别注意：**不要开启 Auto-add to project**，Intent 加入看板和字段初始化由 `intake.yml` 完成。
- [ ] **命令行检查**（只读，模板 Project 和每个新项目都可以用）：
  ```bash
  gh api graphql -f query='{organization(login:"<ORG>"){projectV2(number:<N>){title workflows(first:50){nodes{name enabled}}}}}' \
    --jq '.data.organization.projectV2 | .title, (.workflows.nodes[] | "\(.enabled)\t\(.name)")'
  ```
  所有行都应为 `false`。参考运行中新建项目 Project 的实测结果：5 个内置 workflow 全部为 `false`。

## 4. GitHub App（如尚未创建）

创建和权限配置见 [`playbook.md` 第 9.2 节](playbook.md#92-github-app创建一次)，GHEC 环境见 [`ghec-migration.md`](ghec-migration.md)。

## 5. 每个新项目创建后抽查（约 1 分钟）

- [ ] 新 Project 的 5 个视图都在，② 流程板有 13 列，Slice by 等设置已经从模板带过来（如果没有，按第 2 节补设并 Save）
- [ ] 第 3 节的命令行检查全部为 `false`
- [ ] Project → **⋯** → **Settings** → **Manage access**：5 个 AI-DLC teams 都在列表中
- [ ] 仓库 → **Settings** → **Environments** → `production`：Required reviewers = `aidlc-release`
- [ ] 仓库 → **Settings** → **Rules** → **Rulesets** → `aidlc-default-branch`：处于 Active 状态；Bypass list 中包含 GitHub App（模式为 *For pull requests only*）
