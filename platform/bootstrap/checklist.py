"""无法通过 API 完成、需要在 GitHub UI 手工操作的步骤清单（中文）。选项名一律从 config 读取。"""

from __future__ import annotations

from aidlc_config import status_by_key


def template_project_checklist(cfg: dict, org: str, project_url: str) -> str:
    done = status_by_key(cfg, "done")["name"]
    test = status_by_key(cfg, "test")["name"]
    release = status_by_key(cfg, "gate_release")["name"]
    views = {v["name"]: v for v in cfg["views"]}
    names = list(views)
    roadmap = next((v["name"] for v in cfg["views"] if v["layout"] == "ROADMAP"), None)
    board = next((v["name"] for v in cfg["views"] if v["layout"] == "BOARD" and not v.get("group_by")), None)
    bolt_board = next((v["name"] for v in cfg["views"] if v["layout"] == "BOARD" and v.get("group_by")), None)
    approvals = next((v["name"] for v in cfg["views"] if v.get("group_by") == "Approver Role"), None)

    lines = [
        "",
        "================ 需要在 GitHub UI 手工完成的步骤（API 不支持） ================",
        f"模板 Project：{project_url}",
        "",
        "A. 内置 Workflows（Project 右上角 … → Workflows）",
        "   [ ] 确认内置 workflows 已全部关闭（由 Actions 统一管理状态）。",
        "       脚本已用 deleteProjectV2Workflow 删除了已启用的内置 workflow（API 只能删，不能关闭/配置）；",
        "       如上方有“无法删除内置 workflow”的警告，请在 UI 中逐个关闭：",
        "       Item closed / Pull request merged / Item reopened / Item added to project / Auto-add to project /",
        "       Code changes requested / Code review approved / Auto-close issue / Auto-archive items。",
        f"   原因：例如 “Item closed → Done” 会在 Unit 因 Closes #M 关闭时把卡片直接改成「{done}」，",
        f"   跳过「{test}」「{release}」；Intent 加入看板与字段初始化由 intake.yml 完成（不要开 Auto-add）。",
        "",
        "B. 视图细节（API 没有 slice by / field sum / column limit / roadmap 日期设置）",
    ]
    if board:
        lines.append(f"   [ ] 「{board}」：Slice by = AI-DLC Phase；Field sum 关闭；可给 👤 列设 Column limit（只提示不强制）")
    if approvals:
        lines.append(f"   [ ] 「{approvals}」：Slice by = Status（审批人按 Gate 快速切换）")
    if bolt_board:
        lines.append(f"   [ ] 「{bolt_board}」：如只看当前 Bolt，在过滤器追加 bolt:@current；Slice by = Unit ID 可选")
    if roadmap:
        lines.append(f"   [ ] 「{roadmap}」：Roadmap 的 Date fields 选 Target Date（开始/结束都可用它），Zoom = Quarter；"
                     "visible fields 在 Roadmap 中由 UI 决定")
    lines += [
        "   [ ] 每个视图调整后点 “Save changes”（否则其他人看不到）",
        "   [ ] 如脚本提示“无法删除默认视图 View 1”，在 UI 中删除",
        "",
        "C. 组织设置",
        f"   [ ] 推荐模板：https://github.com/organizations/{org}/settings/projects → Templates → 把「{_title(cfg)}」加入推荐（最多 6 个，只能 UI 配）",
        f"   [ ] Issue Types：https://github.com/organizations/{org}/settings/issue-types 确认 "
        + " / ".join(t["name"] for t in cfg["issue_types"]) + " 已启用（如脚本提示 API 不可用则在此手工创建）",
        "   [ ] 被邀请的成员需在邮件/通知中接受 org 邀请；接受前 team 成员状态为 pending，/approve 会被拒绝",
        "   [ ] 创建并安装 GitHub App `aidlc-bot`（Org Projects RW、Members R；repo Contents/Issues/Pull requests RW、Metadata R），",
        "       安装到 All repositories，然后运行 bootstrap/setup_app_secrets.py",
        "",
        "视图清单：" + "、".join(names),
        "==========================================================================",
    ]
    return "\n".join(lines)


def _title(cfg: dict) -> str:
    from aidlc_config import template_project_title
    return template_project_title(cfg)
