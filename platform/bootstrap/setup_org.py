#!/usr/bin/env python3
"""一次性 org 初始化：Issue Types、Teams（及成员）、模板 Project「AI-DLC 项目模板」。

用法：
  python3 bootstrap/setup_org.py --org <your-org> --members-file env/<your-team>.json --dry-run
  python3 bootstrap/setup_org.py --org <your-org> --members-file env/<your-team>.json
  （成员文件格式见 env/members.example.json）

需要令牌 scope：project、admin:org（gh auth refresh -h github.com -s project,admin:org）。
可重复执行：已存在的资源会被跳过或按 config 补齐。
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import aidlc_config as C  # noqa: E402
import payloads as P  # noqa: E402
import project_ops as PO  # noqa: E402
from checklist import template_project_checklist  # noqa: E402
from gh import (Api, GhError, add_mode_args, api_from_args, done, fail, info,  # noqa: E402
                print_warning_summary, skip, step, warn)


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="AI-DLC：一次性初始化 GitHub org（Issue Types / Teams / 模板 Project）")
    p.add_argument("--org", required=True, help="GitHub org login")
    p.add_argument("--members-file", help='成员文件，格式见 env/members.example.json：{"teams": {"business": ["user"], ...}}')
    p.add_argument("--config", help="配置文件路径（默认 config/aidlc.config.json）")
    p.add_argument("--template-title", help="模板 Project 标题（默认取 config.project_template.title 或「AI-DLC 项目模板」）")
    p.add_argument("--template-repo", help="把模板 Project 关联到该模板仓库（默认 aidlc-project-template，不存在则跳过）")
    p.add_argument("--start-date", help="Bolt 迭代起始日期 YYYY-MM-DD（默认今天）")
    p.add_argument("--prune-options", action="store_true", help="删除线上存在但 config 中没有的单选选项（会清空 item 上的值）")
    p.add_argument("--reset-iterations", action="store_true", help="按 config 重置已存在的 Bolt 迭代")
    p.add_argument("--keep-creator-in-teams", action="store_true",
                   help="创建 team 时 GitHub 会自动把执行者加为 maintainer。提供 --members-file 时，默认把成员文件"
                        "未列出的执行者移出（保证职责分离）；加此参数则保留")
    p.add_argument("--skip-issue-types", action="store_true")
    p.add_argument("--skip-teams", action="store_true")
    p.add_argument("--skip-project", action="store_true")
    add_mode_args(p)
    return p.parse_args(argv)


# --------------------------------------------------------------------------- Issue Types

def setup_issue_types(api: Api, org: str, cfg: dict) -> None:
    step("Issue Types（org 级）")
    try:
        existing = api.get(f"orgs/{org}/issue-types", default=None)
    except GhError as e:
        warn(f"读取 Issue Types 失败（{e}）。可能是套餐/权限不支持，跳过；请在 org 设置中手工配置")
        return
    if existing is None and not api.dry_run:
        warn("Issue Types API 不可用（404），跳过；请在 org 设置 → Planning → Issue types 手工配置")
        return
    existing = existing or []
    create, exist, notes = P.issue_type_plan(cfg["issue_types"], existing)
    for e in exist:
        skip(f"Issue Type `{e['name']}` 已存在")
    for n in notes:
        warn(n)
    if len(existing) + len(create) > C.MAX_ISSUE_TYPES:
        warn(f"Issue Types 将超过 {C.MAX_ISSUE_TYPES} 个上限，后面的可能创建失败")
    for body in create:
        try:
            api.write(f"创建 Issue Type `{body['name']}`", "POST", f"orgs/{org}/issue-types", body)
            if not api.dry_run:
                done(f"已创建 Issue Type `{body['name']}`")
        except GhError as e:
            warn(f"创建 Issue Type `{body['name']}` 失败（{e}）；如为套餐/权限限制，请在 UI 手工创建后继续")


# --------------------------------------------------------------------------- Teams

def setup_teams(api: Api, org: str, cfg: dict, members: dict[str, list[str]], has_members_file: bool,
                keep_creator: bool) -> None:
    step("Teams（closed）与成员")
    me = None if api.offline else (api.get("user", default=None) or {}).get("login")
    org_members: dict[str, bool] = {}

    def is_org_member(user: str) -> bool | None:
        if api.offline:
            return None
        if user not in org_members:
            org_members[user] = api.get(f"orgs/{org}/members/{user}", default=None) is not None
        return org_members[user]

    for key, t in cfg["teams"].items():
        slug = t["slug"]
        team = api.get(f"orgs/{org}/teams/{slug}", default=None)
        created_now = False
        if team:
            skip(f"Team `{slug}` 已存在（{team.get('privacy')}）")
            if team.get("privacy") != "closed":
                warn(f"Team `{slug}` 的可见性是 {team.get('privacy')}，建议改为 closed（visible）")
        else:
            api.write(f"创建 Team `{slug}`（{t['name']}，closed）", "POST", f"orgs/{org}/teams", P.team_body(t))
            created_now = True
            if not api.dry_run:
                done(f"已创建 Team `{slug}`")
        wanted = members.get(key, [])
        for user in wanted:
            m = None if (created_now and api.dry_run) else api.get(f"orgs/{org}/teams/{slug}/memberships/{user}",
                                                                   default=None)
            if m and m.get("state") == "active":
                skip(f"`{user}` 已是 `{slug}` 成员")
                continue
            if m and m.get("state") == "pending":
                skip(f"`{user}` 已被邀请加入 `{slug}`（pending，等待其接受 org 邀请）")
                continue
            member = is_org_member(user)
            extra = "" if member in (True, None) else "（该用户还不是 org 成员：GitHub 会发送 org 邀请，接受后才生效）"
            api.write(f"把 `{user}` 加入 `{slug}`{extra}", "PUT", f"orgs/{org}/teams/{slug}/memberships/{user}",
                      {"role": "member"})
            if not api.dry_run:
                done(f"已把 `{user}` 加入 `{slug}`{extra}")
        if me and me not in wanted:
            mine = {"state": "active"} if (created_now and api.dry_run) else \
                api.get(f"orgs/{org}/teams/{slug}/memberships/{me}", default=None)
            if not mine:
                continue
            if has_members_file and not keep_creator:
                api.write(f"把执行者 `{me}` 移出 `{slug}`（成员文件未列出；创建 team 时被 GitHub 自动加入）",
                          "DELETE", f"orgs/{org}/teams/{slug}/memberships/{me}")
                if not api.dry_run:
                    done(f"已把 `{me}` 移出 `{slug}`")
            else:
                warn(f"执行者 `{me}` 是 `{slug}` 成员（创建 team 时自动加入），这意味着他也能通过该角色的 Gate；"
                     "如需职责分离，请用 --members-file 指定成员（默认会移出未列出的执行者）")


# --------------------------------------------------------------------------- Template project

def setup_template_project(api: Api, org: str, org_node_id: str, cfg: dict, title: str, start: dt.date,
                           args) -> str:
    step(f"模板 Project「{title}」")
    found = PO.find_project(api, org, title)
    if found:
        skip(f"Project 已存在：#{found['number']} {found['url']}")
        project = PO.load_project(api, org, found["number"])
        if project is None:
            fail("读取 Project 详情失败")
    else:
        project = PO.create_project(api, org_node_id, title)
        if not project.get("_simulated"):
            project = PO.load_project(api, org, project["number"])

    step("Status 字段（13 列）")
    PO.ensure_status_field(api, project, cfg, prune=args.prune_options)

    step("自定义字段")
    PO.ensure_custom_fields(api, project, cfg, start, prune=args.prune_options,
                            reset_iterations=args.reset_iterations)

    if not api.dry_run:  # 拿到新字段的 databaseId 供视图使用
        project = PO.load_project(api, org, project["number"])

    step("视图")
    PO.ensure_views(api, org, project, cfg, delete_default=True)

    step("内置 workflows（全部关闭：状态由 Actions 统一管理）")
    PO.remove_builtin_workflows(api, project)

    step("仓库关联（可选）")
    repo_name = args.template_repo or C.template_repo_name(cfg)
    repo = api.get(f"repos/{org}/{repo_name}", default=None)
    if repo:
        PO.link_repository(api, project, repo["node_id"], repo["full_name"])
    else:
        info(f"未找到模板仓库 {org}/{repo_name}，跳过关联（不影响模板）")

    step("标记为模板")
    PO.mark_template(api, project)
    return project.get("url") or f"https://github.com/orgs/{org}/projects/{project.get('number')}"


# --------------------------------------------------------------------------- main

def main(argv=None) -> int:
    args = parse_args(argv)
    api = api_from_args(args)
    try:
        cfg = C.load_config(args.config)
    except C.ConfigError as e:
        fail(str(e))
    start = dt.date.fromisoformat(args.start_date) if args.start_date else dt.date.today()

    members: dict[str, list[str]] = {}
    if args.members_file:
        try:
            mf = json.loads(Path(args.members_file).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            fail(f"读取成员文件失败：{e}")
        members, errs = P.members_plan(mf, cfg)
        if errs:
            fail("成员文件有误：\n  - " + "\n  - ".join(errs))

    step("预检")
    api.check_prereqs(("project", "admin:org"))
    org = PO.get_org(api, args.org)
    info(f"org = {org['login']}（plan: {(org.get('plan') or {}).get('name', '未知')}）")

    if not args.skip_issue_types:
        setup_issue_types(api, args.org, cfg)
    if not args.skip_teams:
        setup_teams(api, args.org, cfg, members, bool(args.members_file), args.keep_creator_in_teams)
    url = f"https://github.com/orgs/{args.org}/projects"
    if not args.skip_project:
        title = args.template_title or C.template_project_title(cfg)
        url = setup_template_project(api, args.org, org["node_id"], cfg, title, start, args)

    print(template_project_checklist(cfg, args.org, url))
    print_warning_summary()
    print("\n下一步：创建 GitHub App 后运行 bootstrap/setup_app_secrets.py，然后用 bootstrap/new_project.py 新建项目。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
