# 迁移到企业 GitHub Enterprise Cloud（GHEC）

> 目标：把在沙箱 org（GitHub Free，AI = Kiro CLI）中验证过的 AI-DLC 看板，部署到你的 GitHub Enterprise Cloud（GHEC）组织，AI 换成 GitHub Copilot（也可以继续使用 Kiro CLI）。
> 看板、Gate、产物格式都不需要修改，变化的只有“谁来生成产物和代码”以及几项组织级设置。
> 涉及 Copilot 计费、功能是否 GA、区域可用性的内容，请以 GitHub 官方文档为准；文中标注“需试点验证”的地方，沙箱里没有实测。

---

## 1. 前置条件

| # | 条件 | 说明 / 在哪里确认 |
|---|---|---|
| 1 | 执行人是目标 org 的 **Organization owner** | 需要创建 teams、Issue Types、rulesets、environments、org 变量和密钥、GitHub App |
| 2 | **Copilot Business 或 Enterprise**，并给开发人员分配席位 | Enterprise / Org → Settings → Copilot → Access。需要席位的是运行 runner、指派 Copilot 的开发人员；只做审批的业务人员不需要 |
| 3 | 策略：**Copilot cloud agent**（原名 Copilot coding agent，策略名可能显示为 “Copilot in the cloud”）已对相关成员和仓库开启 | Org → Settings → Copilot → Policies / Cloud agent。企业级策略优先于组织级策略；如果限制了 *Repository access*，要包含项目仓库 |
| 4 | 策略：**Copilot code review** 已开启 | Org → Settings → Copilot → Policies |
| 5 | **GitHub Actions 已启用**，并允许使用以下 actions | Org → Settings → Actions → General。如果设置了“只允许指定的 actions”，需要放行 `actions/checkout`、`actions/setup-python`、`actions/create-github-app-token`、`actions/github-script` |
| 6 | **Issue Types、sub-issues** 可用 | GHEC 支持。由 `setup_org.py` 创建 |
| 7 | 本机工具：Python 3.11+、`gh` CLI（建议最新版本；沙箱使用 2.106，runner 依赖 `gh issue edit --add-assignee @copilot`）、git | `gh --version` |
| 8 | **SSO 授权**：如果 org 启用了 SAML SSO，执行人的 `gh` 令牌必须获得 SSO 授权 | `gh auth login` 走浏览器流程时按提示 *Authorize*；或在 GitHub → Settings → Applications → Authorized OAuth Apps → GitHub CLI 中对该 org 授权。PAT 需要在 Settings → Developer settings → Tokens 中对 org 点 **Configure SSO → Authorize**。GitHub App 的安装令牌不需要 SSO 授权 |
| 9 | 角色名单（职责分离） | 业务发起人、PO、架构师、开发负责人、发布负责人各 1 名以上。**同一个人不要同时承担业务侧（业务发起人/PO）和工程侧（架构师/开发负责人/发布负责人）的 Gate** |

> 如果企业使用 **Enterprise Managed Users（EMU）** 或 **GHE.com 数据驻留**：runner 支持用 `AIDLC_GITHUB_API` 指定 API 地址，`gh` 支持 `GH_HOST`，但沙箱没有在这些环境中实测，**需试点验证**。

## 2. 创建 GitHub App（AI 的身份，约 5 分钟，UI 操作）

AI-DLC 要求“AI 产出、人审批”：runner 和 Actions 使用这个 App 的令牌，以 `<app-slug>[bot]` 的身份提交 commit、开 PR、评论、更新看板，并在文档 Gate 通过后合并产物 PR。

1. Org → **Settings** → **Developer settings** → **GitHub Apps** → **New GitHub App**
   - GitHub App name：全局唯一，例如 `aidlc-bot-<org>`
   - Homepage URL：任意内部地址
   - Webhook：取消勾选 **Active**（不需要 webhook）
   - Where can this GitHub App be installed：**Only on this account**
2. 权限（只授予以下权限，其余保持 *No access*）：

   | 类别 | 权限 | 级别 | 用途 |
   |---|---|---|---|
   | Repository | Contents | Read and write | 推送 AI 分支、Gate 通过时回写 `questions.md`、合并 PR |
   | Repository | Issues | Read and write | 评论、标签、创建 Unit 子 issue |
   | Repository | Pull requests | Read and write | 开 PR、更新 PR、squash merge |
   | Repository | Metadata | Read-only | 必选 |
   | Organization | Projects | Read and write | 读写 org 级 Project 看板（`GITHUB_TOKEN` 无法访问 org Project） |
   | Organization | Members | Read-only | 校验 `/approve` 评论人所属的 team |

   AI 不会修改 `.github/workflows/`（runner 只提交 `aidlc-docs/`、`app/`、`tests/`、`requirements.txt`），所以**不需要** Workflows 权限。
3. **Create GitHub App** → 记下 **App ID** → 页面下方 **Generate a private key**，下载 `.pem` 文件，保存到仓库目录之外的安全位置。
4. 左侧 **Install App** → 选择目标 org → **All repositories**（推荐，bootstrap 之后新建的仓库自动生效）。如果只能选 *Only select repositories*，每新建一个项目仓库都要手工加进安装范围。

## 3. 部署步骤

以下命令在本机执行；`<ORG>` 为企业 org，`<APP_ID>` 为上一步记下的 App ID。

### 3.1 准备代码与登录

```bash
# 获取本 sample 仓库（platform/ 与 project-template/ 都在其中）
git clone <this-sample-repo-url> aidlc-github-projects
cd aidlc-github-projects/platform

gh auth login                                    # 选择 GitHub.com，并完成 SSO 授权
gh auth refresh -h github.com -s project,admin:org,repo,workflow
python3 -m unittest discover -s tests            # 本地单元测试，不访问网络
python3 bootstrap/sync_config.py --check         # 确认 ../project-template 中的配置副本与平台配置一致
```

### 3.2 把模板仓库推送到企业 org（必须在 `setup_org.py` 之前）

`setup_org.py` 会把模板 Project 关联到模板仓库，`new_project.py` 会从模板仓库生成新仓库，所以先推送模板仓库。

本 sample 仓库中的 `project-template/` 目录需要**单独**作为一个仓库推送（GitHub 的 template repository 以整个仓库为模板，不能指定子目录）。`bootstrap/publish_template.sh` 会打印完整命令（只打印，不执行），核心步骤如下：

```bash
bash bootstrap/publish_template.sh <ORG> --private     # 打印命令，确认后逐条复制执行

# 打印内容大致为：
WORK=$(mktemp -d)
git -C .. archive --format=tar HEAD:project-template | tar -x -C "$WORK"   # 只导出已提交的文件
cd "$WORK" && git init -b main && git add -A && git commit -m "Initial AI-DLC project template"
gh repo create <ORG>/aidlc-project-template --private --source . --push --description "AI-DLC 项目模板"
gh repo edit <ORG>/aidlc-project-template --template          # 标记为模板仓库
```

> 平台目录（`platform/`）在管理员本机运行即可。建议把整个 sample 仓库（或只把 `platform/`）作为内部仓库托管，作为配置的单一事实来源，并对它启用“至少 1 个批准”的 ruleset。

> 模板仓库 `.github/CODEOWNERS` 中写的是占位 org `your-org`，**不需要手工修改**：`new_project.py` 在新仓库中会自动替换为实际 org。

### 3.3 一次性初始化 org

```bash
# 1) 准备角色名单（职责分离）
cp env/members.example.json env/<your-team>.json
#    编辑 env/<your-team>.json，把 org 和 teams 下的成员换成企业的 GitHub 账号，例如：
#    {"org": "<ORG>", "teams": {"business": ["biz-a"], "po": ["po-a"], "architects": ["arch-a"],
#                               "dev_leads": ["dev-a"], "release": ["rel-a"]}}

# 2) 先演练，再执行
python3 bootstrap/setup_org.py --org <ORG> --members-file env/<your-team>.json --dry-run
python3 bootstrap/setup_org.py --org <ORG> --members-file env/<your-team>.json
```

脚本会创建 5 个 Issue Types、5 个 AI-DLC teams 及成员、模板 Project「AI-DLC 项目模板」（字段、5 个视图、删除已启用的内置 workflows、标记为模板）。GitHub 创建 team 时会把执行人自动加为 maintainer；成员文件中没有列出执行人时，脚本会把执行人移出（保证职责分离）。

### 3.4 写入 App 凭据（org 级变量与密钥）

```bash
python3 bootstrap/setup_app_secrets.py --org <ORG> --app-id <APP_ID> --key-file ~/secure/aidlc-bot.private-key.pem
```

写入 org 变量 `AIDLC_APP_ID` 和 org 密钥 `AIDLC_APP_PRIVATE_KEY`（visibility = all）。私钥通过 stdin 传给 `gh secret set`，不会出现在命令行参数中。

### 3.5 UI 手工步骤（约 5 分钟）

按 [`ui-checklist.md`](ui-checklist.md) 完成：推荐模板、Issue Types 检查、视图 Slice by / Roadmap 日期字段 / 列限制、确认内置 workflows 全部关闭。

### 3.6 新建第一个项目（AI = Copilot）

```bash
python3 bootstrap/new_project.py --org <ORG> --repo <repo-name> --title "<项目名称>" \
  --visibility private --ai-agent Copilot --dry-run
python3 bootstrap/new_project.py --org <ORG> --repo <repo-name> --title "<项目名称>" \
  --visibility private --ai-agent Copilot
```

- `--visibility private`（或 `internal`）：GHEC 上 private 仓库支持 rulesets 和 environment required reviewers。参考运行用 public 仓库只是因为 GitHub Free 的限制。
- `--ai-agent Copilot`：仓库变量 `AIDLC_AI_AGENT=Copilot`，新卡片的 `AI Agent` 字段显示 Copilot。
- `production` 环境默认禁止触发部署的人自己审批。参考运行中演示者同时是开发负责人和发布负责人，所以使用了 `--allow-self-review`；正式环境不要加这个参数。
- 脚本可以重复执行：已存在的资源会跳过或按配置补齐，适合处理“中途失败”的情况。参考运行实测耗时约 1 分钟。

### 3.7 项目仓库的补充设置（UI，约 3 分钟）

bootstrap 没有自动配置以下几项，在新仓库中手工设置：

1. **自动请求 Copilot code review**：仓库 → Settings → Rules → Rulesets → `aidlc-default-branch` → 勾选 **Automatically request Copilot code review**（可同时勾选 *Review new pushes*）→ Save。
   **不要**开启 “Allow Copilot approvals to count toward merge requirements”，人工批准才是代码 Gate。
2. **把 CI 设为必需检查（建议）**：同一个 ruleset → 勾选 **Require status checks to pass** → 添加 `pytest`（来自 `ci.yml`）。当前 bootstrap 创建的 ruleset 只要求 1 个人工批准（含 Code Owners），没有强制 CI 通过。
3. **Copilot 开的 PR 能否自动运行 Actions**：默认情况下，Copilot cloud agent 开的 PR 触发的 workflows 需要有写权限的人点 **Approve and run workflows**，`code-pr.yml` 在此之前不会把 Unit 推进到「👤 代码评审」。是否放开这一限制，请按 GitHub 官方文档和企业安全要求决定（**需试点验证**）。
4. （可选）**Copilot cloud agent 的运行环境**：AI 写代码时需要安装 `requirements.txt` 中的依赖。如果企业启用了 Copilot 防火墙或使用私有包仓库，按需添加 `.github/workflows/copilot-setup-steps.yml` 或放行包仓库域名（**需试点验证**）。

### 3.8 开发人员本机

```bash
gh repo clone <ORG>/<repo-name> && cd <repo-name>
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp tools/.env.example tools/.env     # 填写 AIDLC_APP_ID 和 AIDLC_APP_KEY_FILE（私钥放在仓库之外）
set -a; source tools/.env; set +a
python3 tools/aidlc.py status <Intent 编号>
```

- Copilot 路径不需要安装 Kiro CLI。
- App 私钥能让持有人以 bot 身份写仓库。建议只发给少数负责运行 runner 的人员，或者放在企业的密钥管理工具中按需取用。不配置 App 时，runner 会退回使用本人的 `gh` 令牌，看板仍能更新，但评论和 PR 的署名会变成本人（Copilot 开的 PR 作者仍然是 Copilot）。
- 如果本机有**企业 pre-push 合规检查**或需要人工确认推送：`python3 tools/aidlc.py run <N> --manual-push`（或 `export AIDLC_PUSH_MODE=manual`），runner 只 commit；人工 `git push` 之后执行 `python3 tools/aidlc.py publish <N>` 继续。这个模式主要用于本地 AI（Kiro）路径；Copilot 路径的代码由 Copilot 在 GitHub 上推送。

## 4. Copilot 路径端到端怎么走

```
业务：Issue 表单提交 Intent ──► intake.yml：加入看板「💡 意图池」
开发：python3 tools/aidlc.py run <N>
      ├─ 看板 → 🤖（AI Agent = Copilot）
      ├─ 在 Intent 上贴出完整的阶段任务说明（含 PR 中必须包含的标记行）
      └─ gh issue edit <N> --add-assignee @copilot（使用开发人员本人的令牌和 Copilot 席位）
Copilot cloud agent：在 copilot/... 分支上生成产物，开 PR（PR 描述包含 AIDLC-Intent / AIDLC-Stage 标记）
开发：python3 tools/aidlc.py finalize <N>
      └─ 按分支名或 PR 标记找到 PR → 补齐标记和标签 → 校验必需文件 → 统计问题 → 看板 → 👤 Gate → 在 Intent 上评论摘要
业务 / PO / 架构师：在 Intent 下回答 `Qn: X`，评论 /approve
gate-command.yml：校验 team → 按 PR 标记找到 Copilot 的 PR（即使分支是 copilot/...）→ 回写答案到 questions.md
      → App squash merge（ruleset bypass，仅限合并 PR）→ 看板进入下一列；设计 Gate 通过时自动创建 Unit
开发：python3 tools/aidlc.py run <Unit 编号>   ──► 指派 Copilot，任务说明中要求 PR 包含 `AIDLC-Unit: #M` 和 `Closes #M`
Copilot：开代码 PR ──► code-pr.yml：Unit → 👤 代码评审；ruleset 自动请求 Copilot code review（初审）
开发负责人：PR Review → Approve → Merge ──► 🧪 构建测试 ──► deploy.yml：👤 上线审批（production）──► 📈 运行反馈
```

要点：
- **finalize 只用于文档阶段**。代码阶段由 `code-pr.yml` 根据 PR 中的 `AIDLC-Unit:` 标记自动推进。
- **请通过 runner 指派 Copilot**，不要直接在 issue 侧栏选择 Copilot：直接指派时 Copilot 拿不到阶段任务说明和标记行，`code-pr.yml` 和 `gate-command.yml` 无法识别它的 PR。
- Copilot cloud agent **看不到指派之后新增的 issue 评论**。runner 会先贴任务说明再指派；修订（`/changes`）之后重新运行 `run <N>`，会贴出包含修改意见的新说明。对于已经指派过的 issue，再次指派能否触发新一轮工作，以及是否需要改为在 PR 上评论 `@copilot`，**需试点验证**。
- 根据 GitHub 文档，**请求 Copilot 创建 PR 的人不能批准该 PR**（独立审查要求，具体以官方文档为准）。因此运行 `run <Unit>` 指派 Copilot 的人，最好不是做代码 Review 的开发负责人；或者开发负责人团队至少有两个人。

## 5. 试点中要验证的事项

| # | 验证项 | 通过标准 |
|---|---|---|
| 1 | SSO / EMU 下 `gh` 令牌和 App 都能正常读写 org Project | `setup_org.py`、`new_project.py` 无权限报错；intake 后卡片出现在看板上 |
| 2 | 职责分离 | 非对应 team 的成员 `/approve` 被 bot 拒绝；设计 Gate 必须架构师和 PO 都批准 |
| 3 | Copilot 文档阶段 | `run` → Copilot 开 PR → `finalize` → `/approve` → PR 被 App 合并（分支为 `copilot/...` 时也能找到） |
| 4 | Copilot 代码阶段 | Copilot PR 包含 `AIDLC-Unit` 和 `Closes` 标记；`code-pr.yml` 推进 Unit；Copilot code review 被自动请求 |
| 5 | Copilot PR 上的 Actions | 是否需要人工 “Approve and run workflows”；团队能否接受这个额外步骤 |
| 6 | 修订轮次 | `/changes` 之后重新运行 `run`，Copilot 能否读到修改意见并更新原 PR |
| 7 | 独立审查 | 指派 Copilot 的人能否批准该 PR；ruleset 的 “unattributed Copilot PR 需要额外批准” 是否影响流程 |
| 8 | 上线审批 | 禁止自批生效（未使用 `--allow-self-review`）；发布负责人审批后看板进入「📈 运行反馈」 |
| 9 | 网络与合规 | 从企业办公网络访问 GitHub 和 Copilot 的稳定性；如需部署到 AWS 中国区，自建 runner 到 GitHub 和到中国区 AWS 的连通性与认证方式 |
| 10 | 计费 | 一个完整 Intent（3 个文档阶段 + N 个 Unit）消耗的 premium requests 和 Actions 时长，按官网口径估算月度费用 |

## 6. 回滚

按影响从小到大：

| 场景 | 操作 |
|---|---|
| Copilot 效果不理想，先改为人工开发 | `gh variable set AIDLC_AI_AGENT --repo <ORG>/<repo> --body Human`；此后不再运行 runner 的代码阶段，开发人员自己写代码、开 PR（PR 描述包含 `AIDLC-Unit: #M` 和 `Closes #M`），看板和 Gate 不变 |
| 配置修改有问题 | 在平台仓库（`platform/`）中 `git revert` 对应提交 → `python3 bootstrap/sync_config.py` → 按 `playbook.md` 第 8 节重新同步。注意：脚本默认不删除线上多出的选项 |
| 暂停某个项目的自动化 | `gh workflow disable "AIDLC gate command" --repo <ORG>/<repo>`（`AIDLC intake`、`AIDLC code PR`、`AIDLC deploy` 同理）；看板保留，可以手工维护 |
| 完全撤除 | 1）归档仓库：`gh repo archive <ORG>/<repo> --yes`；2）删除或关闭 Project：`gh project close <N> --owner <ORG>`（或 `gh project delete`，不可恢复）；3）卸载 App：Org → Settings → GitHub Apps → Configure → Uninstall；4）删除 org 凭据：`gh secret delete AIDLC_APP_PRIVATE_KEY --org <ORG>`、`gh variable delete AIDLC_APP_ID --org <ORG>`；5）按需删除 5 个 `aidlc-*` teams 和 Issue Types（Issue Types 被 issue 使用时，删除前请确认影响） |

回滚不影响已经合并进仓库的代码和文档，审批记录保留在 issue 评论和 PR 中。

## 7. 沙箱 vs 企业环境差异

| 维度 | 沙箱（已跑通） | 企业 GHEC | 迁移时要做什么 |
|---|---|---|---|
| GitHub 套餐 | GitHub Free 沙箱 org | GitHub Enterprise Cloud | — |
| 仓库可见性 | public（Free 下 private 仓库不支持 rulesets / 环境审批） | private 或 internal | `new_project.py --visibility private` |
| AI 工具 | Kiro CLI，在开发者本机运行 | Copilot cloud agent，在 GitHub 托管环境中运行 | `--ai-agent Copilot`；runner `run` + `finalize` |
| AI 规则文件 | `.kiro/steering/aidlc.md` | `AGENTS.md`、`.github/copilot-instructions.md` | 同源生成，已包含在模板中，无需改动 |
| AI 身份 | App `aidlc-bot-<sandbox-org>[bot]` 署名 commit 和 PR | 文档和代码 PR 的作者是 Copilot；评论、看板更新、合并仍由企业的 App 完成 | 创建企业自己的 App（第 2 节） |
| AI 代码初审 | 无（只有人工 Review） | Copilot code review，由 ruleset 自动请求 | 第 3.7 节第 1 步 |
| 角色账号 | 2 个账号扮演 5 个角色（`<business-user>` = 业务发起人 + PO；`<engineering-user>` = 架构师 + 开发负责人 + 发布负责人） | 每个角色由真实人员担任，建议每个 team 至少 2 人 | `env/<your-team>.json` |
| 发布自审 | 允许（演示者同时是开发和发布） | 禁止 | 默认（测试环境用 `--allow-self-review` 放开） |
| CI 必需检查 | 未设置 | 建议设置 `pytest` 为必需检查 | 第 3.7 节第 2 步 |
| 部署 | 模拟部署（启动应用 + `/health` 冒烟测试） | 真实部署到 AWS | 替换 `deploy.yml` 中的 deploy job（例如使用 `aws-actions/configure-aws-credentials` 加 ECS/Lambda 部署）；部署到 AWS 中国区时考虑自建 runner |
| 推送方式 | 默认由 runner 推送；有 pre-push 合规检查时用手动推送模式 | Copilot 路径由 Copilot 推送；本地 AI 路径按企业规范 | 按需使用 `--manual-push` / `publish` |
| SSO | 无 | 通常启用 SAML SSO 或 EMU | 对 `gh` 令牌做 SSO 授权（第 1 节第 8 项） |
| 计费 | Free 计划下 public 仓库的 Actions 免费 | Copilot 席位、premium requests、Actions 时长 | 按 GitHub 官网口径评估，第 5 节第 10 项 |
