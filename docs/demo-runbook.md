# AI-DLC × GitHub Projects 演示剧本（20–25 分钟）

> 面向：企业的业务负责人与研发负责人。典型痛点：**需求管理落后，业务和开发没有统一的管理面板。**
> 演示人：平台团队或解决方案架构师。环境：一个 GitHub Free 沙箱 org（下文用 `<your-org>` 表示；AI = Kiro CLI）。
> 本剧本里的数字、issue / PR 编号都来自一次已经完整跑通的参考运行（会员积分系统 `loyalty-points`，Intent #1）。你自己跑一轮之后编号会不同，请在演示前把本文中的编号和链接替换为你自己环境中的值。现场可以只做“回放”，也可以“回放 + 一段现场新跑”。
> 账号占位符：`<business-user>` = 业务侧账号，`<engineering-user>` = 工程侧账号（与 `platform/env/members.example.json` 一致）。

---

## 0. 一句话主线

**业务用表单提需求 → AI 生成立项、需求、设计和代码 → 每个关键节点都由对应的人在 GitHub 上审批，并且有记录 → 一张看板同时给业务和开发看。**

演示时反复回到这三点：
1. **一张板，两种人**：业务看“业务全景 / 我的待审批”，开发看“流程板 / Bolt 看板”，用的是同一份数据。
2. **AI 执行，人把关**：看板的列在“🤖 AI 执行”和“👤 人工 Gate”之间交替；AI 的提交、PR、评论都以 bot 身份署名，审批只能由人完成。
3. **可复用**：一条命令新建一个项目（实测 68 秒），流程定义在一个配置文件里。

---

## 1. 演示前检查清单（提前 30 分钟完成）

### 1.1 两个浏览器 Profile（角色严格分离）

| Profile | 登录账号 | 扮演角色（team） | 建议 |
|---|---|---|---|
| A「业务」 | `<business-user>` | 业务发起人（`aidlc-business`）+ PO（`aidlc-po`） | 用不同颜色的 Chrome 主题，切换时观众能看出来“换人了” |
| B「工程」 | `<engineering-user>` | 架构师（`aidlc-architects`）+ 开发负责人（`aidlc-dev-leads`）+ 发布负责人（`aidlc-release`） | 同上 |
| （AI） | GitHub App `aidlc-bot-<your-org>[bot]` | AI 的身份：所有 AI 产出的 commit、PR、看板更新都由它署名 | 不需要登录，由 `aidlc-board` skill 和 Actions 使用 App 私钥换取令牌 |

> 为什么要两个人：GitHub 不允许 PR 作者批准自己的 PR；AI-DLC 也要求业务侧和工程侧职责分离。所以“设计&Bolt评审”必须由架构师和 PO **两个人分别** `/approve` 才能通过。

### 1.2 浏览器标签页（建议按演示顺序打开）

> `<P1>` = `loyalty-points`（参考运行）的 Project 编号，`<P2>` = `coupon-center`（现场新跑）的 Project 编号；`#N` 为参考运行中的 issue / PR 编号，请替换为你环境中的实际编号。

Profile B（工程）：
1. 看板 · 会员积分系统 ② 流程板：https://github.com/orgs/<your-org>/projects/<P1>/views/2
2. 看板 · 会员积分系统 ① 业务全景：https://github.com/orgs/<your-org>/projects/<P1>/views/1
3. Intent #1（完整审批历史）：https://github.com/<your-org>/loyalty-points/issues/1
4. 设计产物 PR #5（已合并）：https://github.com/<your-org>/loyalty-points/pull/5
5. U1 代码 PR #12：https://github.com/<your-org>/loyalty-points/pull/12
6. 上线审批记录（Actions run）：https://github.com/<your-org>/loyalty-points/actions/runs/<run-id>
7. 看板 · 会员积分系统 ④ Bolt 看板：https://github.com/orgs/<your-org>/projects/<P1>/views/4
8. Incident #14 / 新 Intent #15：https://github.com/<your-org>/loyalty-points/issues/14 、 …/issues/15
9. 平台自身的变更 PR #3、#6：https://github.com/<your-org>/loyalty-points/pull/3 、 …/pull/6
10. 新项目看板 · 优惠券中心：https://github.com/orgs/<your-org>/projects/<P2>/views/2

Profile A（业务）：
1. 看板 ③ 我的待审批：https://github.com/orgs/<your-org>/projects/<P1>/views/3
2. 现场新跑用的仓库 Issues 页：https://github.com/<your-org>/coupon-center/issues

> 看板（Project）是 private，只有 org 成员能打开。客户只看演示者的屏幕，不需要账号。

### 1.3 终端（Profile B 的那台机器）

```bash
# gh 同时登录了两个账号，确认当前激活的是工程侧账号
gh auth switch -u <engineering-user>
gh auth status                     # 需要 project 权限

# 现场新跑用 coupon-center（首次需要克隆与准备环境）
cd <your-workspace>                # 已克隆 loyalty-points 的工作目录
[ -d coupon-center ] || gh repo clone <your-org>/coupon-center
cd coupon-center
[ -d .venv ] || (python3 -m venv .venv && .venv/bin/pip install -r requirements.txt)
[ -f tools/.env ] || cp ../loyalty-points/tools/.env tools/.env   # App 凭据（.env 已在 .gitignore 中）
set -a; source tools/.env; set +a

kiro-cli --version                 # 确认 Kiro CLI 已登录且可用
```

在 `coupon-center` 目录打开 Kiro（IDE 或 `kiro-cli chat`），问一句“现在有哪些 Intent？分别到哪一步了？”。Kiro 能加载 `aidlc-board` skill 并返回看板状态，就说明 skill、App 凭据和看板配置都正常。

- 终端字体放大到 18pt 以上；浏览器缩放 125%。
- 如果本机有**企业 pre-push 合规检查**或需要人工确认推送，在 `tools/.env` 中设置 `AIDLC_PUSH_MODE=manual`：skill 在 AI 生成并以 bot 身份 commit 后会停下来，给出要执行的 `git push` 命令；你推送后对 AI 说“push 完了，继续”，skill 再开 PR 并推进看板。

### 1.4 重置策略（每次演示前选一种）

| 方案 | 做法 | 优点 | 风险 |
|---|---|---|---|
| **A. 回放 + 现场新跑（推荐）** | 第 1–3 幕在 `coupon-center`（Project <P2>，干净的新项目）上现场提交 Intent、跑立项分析、做 Go/No-Go；第 4–8 幕回放 `loyalty-points` 的真实历史 | 有“现场感”，又不依赖 AI 速度 | Kiro 生成可能需要数分钟到十几分钟，见第 3 节兜底 |
| B. 纯回放 | 全程只看 `loyalty-points`（Project <P1>）的历史 | 零风险，时间可控 | 缺少现场操作 |
| C. 每场一个新项目 | 演示前（或在第 8 幕现场）运行 `new_project.py` 新建 `coupon-center-<日期>`，在它上面新跑 | 每场都是干净环境，不需要清理 | 会在 org 里积累演示项目，需要定期清理（见下） |

规则：
- **不要改动 `loyalty-points` 和 Project <P1>**，它们是“标准历史”。Intent #15 停在「🤖 需求拆解」，可以在第 2 幕用来演示“问 skill 进度”，但不要在上面触发新的阶段或审批。
- `coupon-center` 一旦被现场用过，下一场就换方案 C 再建一个新项目，不需要手工清理卡片。
- 清理旧的演示项目（**不可恢复**，只对演示项目执行，绝不要删 `loyalty-points`、`aidlc-*` 仓库、模板 Project 或 Project <P1>）：
  ```bash
  gh auth refresh -h github.com -s delete_repo
  gh repo delete <your-org>/<演示仓库名> --yes
  gh project delete <Project 编号> --owner <your-org>
  ```

### 1.5 最后确认（5 分钟）

- [ ] Project <P1> ② 流程板能看到：Intent #1 在「🤖 Bolt构建中」，U1（#7）和 U2（#8）在「✅ 完成」，U3–U5 在「🤖 Bolt构建中」，Task #13 在「🤖 Bolt构建中」，Incident #14 在「📈 运行反馈」，Intent #15 在「🤖 需求拆解」
- [ ] Project <P2>（优惠券中心）为空，5 个视图都在
- [ ] 在 coupon-center 目录的 Kiro 里问过一次进度，确认 `aidlc-board` skill 能加载并返回看板状态（见 1.3）
- [ ] 手机静音，关闭通知；PPT 里准备一页“沙箱 vs 企业环境”（可直接用 `ghec-migration.md` 最后的表格）

---

## 2. 分幕剧本

> 时间合计约 24 分钟。“账号”一栏指在哪个浏览器 Profile 或终端里操作。

### 第 0 幕 · 开场：一张板解决什么问题（2 分钟）

- **目的**：对上客户的痛点，“需求散落在邮件、IM 和 Excel 里，业务看不到开发进度，开发不知道需求有没有拍板”。
- **操作**：Profile B，打开 Project <P1>「① 业务全景」（Roadmap），再切到「② AI-DLC 流程板」。
- **观众应看到**：
  - 业务全景：Intent 按 AI-DLC Phase 分组，按 Target Date 显示在时间轴上（Intent #1 目标日期 2027-03-31，Intent #15 目标日期 2027-04-30）。
  - 流程板：13 列，🤖 列和 👤 列交替；卡片上有 `Waiting On`（现在在等 AI 还是在等人）、`Approver Role`（等哪个角色）、`AI Agent`。
- **讲解要点**：
  - AI-DLC 的三个阶段（Inception → Construction → Operation，前面加上业务立项 Ideation）直接对应看板的列。
  - “卡在谁身上”一眼可见：`Waiting On = 👤 Human` 时，`Approver Role` 告诉你该找谁。
  - 看板上的卡片**不是人拖动的**，全部由自动化按审批结果推进（内置 workflows 已关闭）。

### 第 1 幕 · 业务提交 Intent（2 分钟，现场）

- **目的**：业务人员不需要懂 Git，用表单就能提需求。
- **操作**：Profile A（`<business-user>`）→ `coupon-center` → Issues → New issue → 选「Intent」表单，填写示例：
  - 背景：会员积分可以兑换优惠券，但优惠券的发放和核销分散在各门店系统里，运营无法统一配置和统计。
  - 业务目标：1）运营统一配置券模板；2）会员领券、门店核销；3）核销数据可统计。
  - 目标用户：运营、门店店员、会员
  - 成功指标：券核销率 ≥ 30%
  - 约束与截止日期：2027-06-30 前上线
  - 优先级：P1 - 高
- **观众应看到**（通常几十秒内，取决于 Actions 排队）：bot `aidlc-bot-<your-org>[bot]` 回复“已收到您的业务意图”，并提示“已识别目标日期 2027-06-30，写入看板 Target Date”；Project <P2> 流程板的「💡 意图池」出现这张卡，`Waiting On = 👤 Human`，`AI-DLC Phase = Ideation`。
- **讲解要点**：这一步对应 AI-DLC 的 Intent（业务意图），是所有后续工作的起点和追溯的根。

### 第 2 幕 · AI 立项分析（3 分钟，现场启动 + 回放）

- **目的**：展示“人发起、AI 执行”，以及 AI 先提问、不瞎猜。
- **操作**：工程侧，在 `coupon-center` 目录的 Kiro 中对 AI 说：
  > 跑 Intent #1 的下一阶段

  `aidlc-board` skill 先查看板，判断出当前处于立项分析阶段，再调用 AI 生成产物。卡片立刻变成「🤖 立项分析」，`Waiting On = 🤖 AI`。**AI 生成期间切到浏览器回放 loyalty-points**（不要盯着 Kiro 等）。
  - 手动推送模式下，skill 生成完会停下来并给出 `git push` 命令；推送后对 AI 说“push 完了，继续”。
  - 想让观众看到“skill 怎么判断进度”，可以先问一句“Intent #1 现在到哪一步了？”，再让它跑下一阶段。
- **回放**：Profile B → Intent #1，滚动到第一条 “AI 已完成「立项分析」（Revision #0，Kiro）”评论。
- **观众应看到**：
  - AI 生成了 3 份产物（意图陈述、范围文档、立项简报）和 **9 个澄清问题**（Q1–Q9）；每题标注由哪个角色回答（`[业务发起人]`、`[PO]`、`[架构师]`），并给出选择题和推荐选项。
  - 产物以 PR #2 的形式提交，PR 作者是 bot；初版建议是“**有条件 Go**”。
- **讲解要点**：
  - 开发者不需要记命令：在 IDE 里用自然语言让 AI 执行，skill 遇到人工 Gate 会停下来说明该谁做什么，不会代人审批。
  - AI-DLC 原则“先提问，再假设”：AI 会先把不确定的地方问清楚；没有答案时才按推荐选项先做，并在产物里标注 `[假设]`。
  - “产物即代码”：AI 的文档以 PR 提交，可以看到每次改了什么，审批也有记录。

### 第 3 幕 · Go/No-Go：回答问题、要求修改、权限校验（3 分钟）

- **目的**：展示业务方如何“拍板”，以及审批不能被冒名代替。
- **回放**（Intent #1 的评论区）：
  1. `<business-user>` 以业务发起人和 PO 身份评论 `Q1: A`、`Q2: B（积分获得后 12 个月过期）`……，`<engineering-user>` 以架构师身份回答 Q7、Q8。
  2. `<business-user>` 评论 `/changes 已回答全部 9 个问题，请据此修订……`，bot 回复“🔁 要求修改”，修订轮次 0 → 1，卡片退回「🤖 立项分析」。
  3. AI 修订后（Revision #1）：**结论从“有条件 Go”升级为“建议 Go”**；同时**发现新的矛盾并追加 Q10、Q11**（“12 个月过期按什么顺序扣减”“退货回收时积分已被兑换怎么办”）。这正是 AI-DLC 的“矛盾检测”原则：前面的回答引出了新的问题。
  4. `<business-user>` 回答 `Q10: A`、`Q11: A`，评论 `/approve`。bot 回复“✅ Gate 通过：👤 Go/No-Go”，表格里有审批人、角色、时间、合并的 PR #2、修订轮次 1；PR #2 由 bot 自动合并。
- **现场（可选，30 秒）**：如果第 2 幕的 Kiro 已经完成，coupon-center 的卡片会进入「👤 Go/No-Go」。用 **Profile B（工程账号）** 在 coupon-center 的 Intent 下评论 `/approve`。
  - **观众应看到**：bot 回复“⛔ 您不在本节点「👤 Go/No-Go」的审批团队中，指令未执行”，并说明需要业务发起人团队的成员。
  - 再用 **Profile A** 评论 `/approve`，审批通过，PR 被自动合并，卡片进入「🤖 需求拆解」。
- **讲解要点**：
  - 看板拖动本身没有权限控制，所以**审批不靠拖卡片**，而是靠在 Intent 下评论指令；GitHub Actions 会校验评论人是否属于对应的 team，再推进看板并留下审计记录。
  - 业务方全程只用了表单和评论，不需要懂 PR。

### 第 4 幕 · 需求评审与设计评审：两个人审批，自动拆出 Unit（4 分钟）

- **目的**：展示 AI 把需求拆到“开发可以直接动手”的粒度，以及多角色共同审批。
- **回放**：
  1. Intent #1 → “AI 已完成「需求拆解」”评论：**8 条功能需求（FR1–FR8）、6 条非功能需求（NFR1–NFR6）、9 个用户故事**（US1.1…US7.2，每个故事都有 Given/When/Then 验收标准），新问题从 **Q12** 开始编号（Q12–Q17）。PO `<business-user>` 回答后 `/approve`，PR #4 合并。
  2. “AI 已完成「设计与拆分」”评论：8 个组件、**6 条架构决策（ADR-001…006）**、**5 个 Unit**、**3 个 Bolt**，新问题 Q18–Q23。
  3. 架构师 `<engineering-user>` 先 `/approve` → bot 回复“🟡 已记录架构师的批准，**还需要 PO 批准**”（只有一半审批，不会放行）。
  4. PO `<business-user>` 回答 Q21、Q22 后 `/approve` → “✅ Gate 通过：👤 设计&Bolt评审，架构师 + PO 均已批准”，PR #5 合并，**自动新建 Unit #7–#11**。
  5. 打开 PR #5 → Files changed → `aidlc-docs/intent-1/inception/design/questions.md`：6 个在 issue 评论里给出的答案已经被**自动写回**到 `[Answer]:`，并注明“来自 issue 评论 @某人”。
  6. 打开「④ Bolt 看板」：U1 在 Bolt 1（walking skeleton，最小可运行的端到端切片），U2/U5 在 Bolt 2，U3/U4 在 Bolt 3；Intent #1 的子 issue 进度条显示在卡片上。
- **讲解要点**：
  - 问题编号在一个 Intent 内**全局唯一**（立项 Q1–Q11 → 需求 Q12–Q17 → 设计 Q18–Q23），在评论里写 `Q12: A` 不会产生歧义。
  - 答案会在所有后续阶段累积传递，Gate 通过时写回产物，保证合并进主干的文档是“已回答”的状态。
  - Bolt 是 AI-DLC 的短迭代（这里 3 天一个），**价值排序是人的判断**，所以 Bolt 顺序由 PO 确认（Q21）。
- **注意**：不要打开 `ideation/questions.md` 或 `requirements/questions.md` 来展示答案回写。那两个阶段是在“Gate 写回答案”功能上线之前通过的，文件里 Q10–Q17 的 `[Answer]:` 仍然是空的（答案在 Intent #1 的评论里）。演示答案回写请用设计阶段的 `questions.md`。

### 第 5 幕 · Bolt 构建：AI 写代码，人做真实的 Review（3 分钟）

- **目的**：展示 AI 生成的代码怎样被人有效把关，而不是“AI 写完直接上线”。
- **操作 / 回放**：Profile B → PR #12。
  - 作者 `aidlc-bot-<your-org>[bot]`；**974 行新增、10 个文件、19 个测试**；PR 描述里列出了每条验收标准（AC1.1.1…）对应的测试。
  - 看 Review：开发负责人 `<engineering-user>` 逐项确认了幂等、积分计算、FIFO 过期、越权与脱敏，同时**指出一个真实风险**：鉴权是请求头模拟的，任何调用方都能冒充上游系统，**不能直接用于生产**。
  - 这个风险被登记为 Task #13（挂在 Intent #1 下），PR 按“walking skeleton 可上线到模拟环境”的结论 Approve 并合并。
- **观众应看到**：U1 卡片按「🤖 Bolt构建中 → 👤 代码评审 → 🧪 构建测试」流转；分支规则要求至少 1 个人工批准（含 Code Owners），AI 无法批准自己的 PR。
- **讲解要点**：
  - AI-DLC 的“人在回路”：AI 负责产出，人负责判断。这次 Review 发现的鉴权问题，正是需要人去判断的地方。
  - 测试可以追溯到验收标准，Review 的效率更高。
  - 代码 Gate 用的是 GitHub 原生的 PR Review，研发团队不需要改变习惯。

### 第 6 幕 · 上线审批（2 分钟）

- **目的**：展示生产部署也有一个独立的审批节点。
- **回放**：Profile B → 该次部署的 Actions run。
  - 合并到 main 后，部署流程先把 U1 推进到「👤 上线审批」，然后在 `production` 环境前**暂停**，等发布负责人审批。
  - 审批记录：`<engineering-user>`（发布负责人）批准，备注“Bolt 1（U1 walking skeleton）上线到 production（模拟）。已知阻塞项 #13 不影响模拟环境。”
  - 部署后自动冒烟测试 `GET /health`；Intent #1 下出现“🚀 部署记录”评论（版本、审批人、冒烟结果、Actions 链接）；U1 进入「✅ 完成」。
- **讲解要点**：
  - 三类审批各用 GitHub 的原生机制：文档用评论指令，代码用 PR Review，上线用 Environment 审批。
  - 沙箱中是“模拟部署”，客户环境可以把这一步换成真实的 AWS 部署（ECS、Lambda 等）。
  - 只合并文档、或者没有待上线卡片的变更，不会触发上线审批（避免“空审批”）。

### 第 7 幕 · 运行反馈形成闭环（2 分钟）

- **目的**：展示 Operation 阶段的反馈怎样变成新的需求（AI-DLC 4.7 → 1.1）。
- **回放**：
  1. Incident #14（`<business-user>` 提交）：“店员查询看不到积分到期信息”，自动进入「📈 运行反馈」并挂到 Intent #1 下。
  2. 业务评估“不是故障，属于体验改进”，新建 Intent #15「积分即将过期提醒」，自动进入「💡 意图池」，目标日期 2027-04-30。
  3. 打开「⑤ 运行与反馈」视图。
- **讲解要点**：需求来源不只是业务的新想法，也来自线上运行的反馈；它们进入同一个意图池，由业务统一排序。

### 第 8 幕 · 可复用、可演进（2 分钟）

- **目的**：打消“只是一个定制 demo”的疑虑。
- **操作 / 回放**：
  1. Project <P2>（优惠券中心）：由一条命令生成，**实测 68 秒**，包括仓库、看板（字段和 5 个视图）、teams 权限、production 环境、分支规则、仓库变量：
     ```bash
     python3 bootstrap/new_project.py --org <your-org> --repo coupon-center --title "优惠券中心" --allow-self-review
     ```
     现场想再演示一次时，可以先加 `--dry-run` 只打印计划，或者换一个新名字真正执行（方案 C）。
  2. PR #3、#6：沙箱跑通过程中发现的平台问题（例如答案在下一阶段丢失、问题编号冲突、合并平台变更也弹出上线审批），**同样由 bot 开 PR、架构师 Review 后合并**。平台自身也遵守同一套规则。
- **讲解要点**：看板列、字段、Gate 规则都在一个配置文件 `config/aidlc.config.json` 里，改流程就是改配置，再同步到各个项目。

### 第 9 幕 · 到客户环境：换成 GitHub Copilot（1 分钟）

- **讲解**：看板、Gate、产物格式与具体 AI 工具无关。在客户的 GitHub Enterprise Cloud 上：
  - 文档和代码阶段：开发者对 AI 说“把 #N 交给 Copilot”，skill 把任务说明贴到 issue 上，并把 issue 指派给 Copilot cloud agent，由 Copilot 开 PR；
  - Copilot code review 由分支规则自动请求，作为人工 Review 之前的初审，但**人工批准仍然是 Gate**；
  - 切换只需要把仓库变量 `AIDLC_AI_AGENT` 设为 `Copilot`。
- 详细步骤见 [`ghec-migration.md`](ghec-migration.md)。

---

## 3. 兜底：现场 Kiro 生成慢或失败

| 情况 | 处理 |
|---|---|
| 第 2 幕 Kiro 超过 2 分钟还没完成 | 不等，直接按剧本回放 loyalty-points 的立项分析（Intent #1 第一条 AI 评论）。在第 4 幕结束或问答时再回到 coupon-center 看结果 |
| 到第 8 幕结束仍未完成 | 说明“AI 正在后台按同样的规则生成，完成后卡片会自动进入 Go/No-Go”，演示后把链接发给客户 |
| Kiro 报错或超时（默认 30 分钟） | skill 会说明失败原因，卡片停在「🤖 立项分析」。演示中不要排查；演示后在 Kiro 中重新说“跑 Intent #1 的下一阶段”（后台排查时也可直接运行 `python3 tools/aidlc.py run 1 --timeout 45`） |
| 现场网络不稳定 | 改用方案 B（纯回放）。所有回放页面可以提前截图，放进 PPT 备用 |
| 需要讲清楚“AI 收到了什么指令” | 在 Kiro 中说“预览 Intent #1 下一阶段要发给 AI 的指令”，skill 会以 dry-run 方式打印完整的 prompt 和计划执行的操作，不做任何修改 |
| bot 没有回复评论指令 | 打开仓库 Actions 页，查看 `AIDLC gate command` 是否在排队。GitHub Free 的 Actions 偶尔排队 10–30 秒，提前跟观众说明“稍等片刻” |

---

## 4. 常见问题（建议准备的回答）

> 涉及价格、合规、区域可用性的问题，回答要留余地，并建议客户以 GitHub 和 AWS 的官方文档为准。

**Q1. 数据安全：代码和需求文档存在哪里？AI 能看到什么？**
需求、产物文档、代码都存放在客户自己的 GitHub 组织中，客户环境可以使用 private 仓库。AI 只能访问它被授权的仓库，以及 issue 上的任务说明。沙箱里的 Kiro 在开发者本机运行；客户环境中的 Copilot cloud agent 在 GitHub 托管的环境中运行。Copilot Business/Enterprise 的数据处理方式（是否用于模型训练、数据保留时长等）请以 GitHub Copilot Trust Center 和客户与 GitHub 签署的合同条款为准。GitHub App 的权限是最小化的：只有仓库内容、issue、PR、org Project 的读写，以及成员只读。

**Q2. 和 Jira 比有什么区别？我们已经在用 Jira 了。**
GitHub Projects 的优势是需求、文档、代码、审批、部署都在同一个平台上，看板状态可以直接由 PR 和部署事件驱动，不需要两边同步。Jira 在复杂的工作流权限、跨项目报表、非研发团队协作方面更成熟。如果客户已经深度使用 Jira，可以只把研发执行部分（Unit/Task 和 PR）放到 GitHub，或者通过 GitHub 与 Jira 的官方集成双向关联；这套 demo 的 Gate 和自动化目前只实现在 GitHub 一侧。

**Q3. Copilot 的费用怎么算？**
这里只说明计费口径，具体价格请查看 GitHub 官网的定价页面：按席位订阅 Copilot Business 或 Enterprise；Copilot cloud agent 和 code review 等功能还会消耗 premium requests，以及 Actions 或云端沙箱的计算时长。只参与审批的业务人员不需要 Copilot 席位，需要席位的是触发或指派 Copilot 的开发人员。具体规则以 GitHub 官方文档和客户的合同为准。

**Q4. 审批能不能强制？会不会有人直接拖卡片，或者绕过审批？**
能强制。审批不依赖看板拖动：文档 Gate 由 Actions 校验评论人所属的 team；代码 Gate 由分支规则（ruleset）强制要求至少 1 个人工批准（含 Code Owners）；上线 Gate 由 `production` 环境的 required reviewers 强制。如果有人手工拖动卡片，并不会合并 PR 或触发部署，审计记录里也能看到。需要注意的是，org 和仓库管理员默认可以绕过部分保护规则，客户环境应收紧 ruleset 的 bypass 名单和环境的管理员绕过设置，并开启“禁止自己审批自己触发的部署”（`--prevent-self-review`）。

**Q5. 多个团队、多个项目怎么用？**
每个倡议一条命令生成“一个仓库 + 一张看板”，项目之间互不干扰；org 级的 Project 视图也可以汇总多个仓库。当前版本的 5 个审批 team 是 org 级共享的（同一个业务发起人 team 审批所有项目）。如果不同事业部需要不同的审批人，有两种做法：按事业部拆分 org，或者扩展配置，让每个项目使用自己的 team。后者需要少量改造，建议在 POC 中评估。

**Q6. 流程能改吗？比如加一个安全评审，或者把 13 列合并成更少的列？**
能改。列、字段、选项、视图、每个 Gate 需要哪些 team 批准，都定义在 `config/aidlc.config.json` 中。例如给设计评审加一个“安全官”team，只需要修改配置并运行同步脚本。新增一个全新的 AI 阶段（新的产物类型）还需要补充对应的 prompt 模板，属于小规模定制。

**Q7. 在中国访问 GitHub 和 Copilot 要注意什么？能部署到 AWS 中国区吗？**
GitHub Enterprise Cloud 和 Copilot 是部署在海外的 SaaS 服务（GitHub 托管的 runner 和 Copilot 运行环境也在海外）。从中国大陆访问时的网络质量、跨境数据传输的合规要求，需要客户结合自身的合规政策评估，并以 GitHub 官方条款和客户法务意见为准，我们不对可用性做承诺。如果要部署到 AWS 中国区（北京 cn-north-1 / 宁夏 cn-northwest-1），建议在中国区自建 Actions runner 执行部署步骤，并预先验证 runner 与 GitHub 之间的网络连通性、到中国区 AWS 的身份认证方式（例如 OIDC 或访问密钥）。这部分建议放在 POC 中实测。

**Q8. AI 生成的代码质量怎么保证？**
有三层保障：第一，AI 必须为每条验收标准写测试，skill 在提交前会在本地跑一遍测试，失败的 PR 会以草稿形式提交；第二，CI 会在每个 PR 上再跑一次测试；第三，开发负责人做真实的 Review。这次演示中的鉴权风险就是在人工 Review 中发现的。客户环境还可以叠加 Copilot code review、代码扫描等工具作为初审。

**Q9. 业务人员需要学 Git 或 PR 吗？**
不需要。业务人员只需要：用表单提交 Intent；阅读 AI 生成的文档（在 issue 的摘要评论里或 PR 页面中）；在 issue 下回复 `Q1: A` 回答问题、`/approve` 审批。PR 的合并由 bot 自动完成。

**Q10. 能不能不用 Copilot，用其他 AI 工具？**
可以。看板、Gate 和产物格式与具体 AI 工具无关，沙箱用的就是 Kiro CLI。AI 规则由同一个来源生成（Kiro steering、`AGENTS.md`、`copilot-instructions.md`），开发者入口 `aidlc-board` skill 遵循 Agent Skills 规范，Kiro 和 GitHub Copilot 都会加载同一个 skill；换工具时只需要切换仓库变量 `AIDLC_AI_AGENT`。

---

## 5. 演示用的关键事实（速查）

| 项目 | 数值 / 链接 |
|---|---|
| 立项分析 | 11 个问题（Q1–Q9 首轮，Revision 1 新增 Q10/Q11）；建议从“有条件 Go”升级为“建议 Go”；PR #2 |
| 需求拆解 | 8 FR、6 NFR、9 个用户故事、问题 Q12–Q17；PO 审批；PR #4 |
| 设计与拆分 | 8 个组件、6 条 ADR、5 个 Unit、3 个 Bolt、问题 Q18–Q23；架构师先批（等待中）+ PO 后批；6 个答案回写；PR #5 |
| 自动创建的 Unit | #7 U1（Bolt 1）、#8 U2 和 #11 U5（Bolt 2）、#9 U3 和 #10 U4（Bolt 3） |
| U1 代码 | PR #12：974 行新增、10 个文件、19 个测试，测试对应验收标准编号；Review 发现模拟鉴权风险 → Task #13 |
| 上线 | `production` 环境审批人 `<engineering-user>`（发布负责人）；冒烟测试 `/health` 通过；U1 → ✅ 完成 |
| 反馈闭环 | Incident #14 → Intent #15（目标日期 2027-04-30） |
| 新项目 | `coupon-center` + Project <P2>，实测 68 秒 |
| 平台变更 | PR #3（手动推送模式、跨阶段答案传递、问题全局编号）、PR #6（Gate 回写答案、跳过空上线、Actions 升级） |
