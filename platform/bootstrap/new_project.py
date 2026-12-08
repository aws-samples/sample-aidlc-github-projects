#!/usr/bin/env python3
"""一条命令新建一个 AI-DLC 项目：仓库（来自模板仓库）+ Project（复制模板 Project）+ 权限/规则/环境。

用法：
  python3 bootstrap/new_project.py --org <your-org> --repo loyalty-points --title "会员积分系统" --dry-run
  python3 bootstrap/new_project.py --org <your-org> --repo loyalty-points --title "会员积分系统"

前置：
  1. 本 sample 仓库中的 project-template/ 目录已作为一个独立仓库推送到 <your-org>/aidlc-project-template，
     并在 Settings 中勾选 Template repository（命令见 bootstrap/publish_template.sh，它只打印命令）。
     仓库名不同时用 --template-repo 指定。
  2. 已运行 setup_org.py（teams、模板 Project）与 setup_app_secrets.py（AIDLC_APP_ID / AIDLC_APP_PRIVATE_KEY）。
可重复执行：已存在的仓库/Project/标签/规则会被跳过或按 config 更新。
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import sys
import time
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))

import aidlc_config as C  # noqa: E402
import payloads as P  # noqa: E402
import project_ops as PO  # noqa: E402
from gh import (Api, GhError, add_mode_args, api_from_args, done, fail, info,  # noqa: E402
                print_warning_summary, skip, step, warn)

REPO_READY_POLL_INTERVAL_S = 3  # 等待 GitHub 异步生成模板仓库时的轮询间隔（总时长受 timeout 限制）
SOURCE_ORG_IN_TEMPLATE = "your-org"  # 模板仓库 CODEOWNERS 中的占位 org（@your-org/<team>），新仓库中替换为实际 org


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="AI-DLC：新建项目（仓库 + Project + 权限 + 规则 + 环境）")
    p.add_argument("--org", required=True)
    p.add_argument("--repo", required=True, help="新仓库名，如 loyalty-points")
    p.add_argument("--title", required=True, help="Project 标题，如「会员积分系统」")
    p.add_argument("--template-repo", help="<org> 下的模板仓库名（默认 aidlc-project-template）。"
                   "模板仓库 = 把本 sample 的 project-template/ 目录单独推送为一个 GitHub template repository")
    p.add_argument("--template-project", help="模板 Project 标题（默认「AI-DLC 项目模板」）")
    p.add_argument("--visibility", choices=["public", "private", "internal"], default="public",
                   help="仓库可见性（GitHub Free 下 private 仓库不支持 rulesets / 环境审批，默认 public）")
    p.add_argument("--ai-agent", default="Kiro", help="写入仓库变量 AIDLC_AI_AGENT（取值见 config 中 AI Agent 选项）")
    p.add_argument("--app-id", type=int, help="GitHub App ID（默认读取 org 变量 AIDLC_APP_ID），用于 ruleset bypass")
    p.add_argument("--start-date", help="Bolt 迭代起始日期 YYYY-MM-DD（默认今天）")
    p.add_argument("--reset-iterations", action="store_true", help="对已存在的 Project 也重置 Bolt 迭代")
    p.add_argument("--prune-options", action="store_true",
                   help="删除线上存在但 config 中没有的单选选项（会清空 item 上的该值；默认保留）")
    p.add_argument("--team-permission", default="push", choices=["pull", "triage", "push", "maintain"],
                   help="AI-DLC teams 对仓库的权限（默认 push：CODEOWNERS 要求代码所有者有写权限）")
    p.add_argument("--project-team-role", default="WRITER", choices=["READER", "WRITER"],
                   help="AI-DLC teams 在 Project 中的角色")
    p.add_argument("--allow-self-review", action="store_true",
                   help="允许部署的触发者自己审批 production 环境（默认禁止；只建议在一人兼任多个角色的测试环境中使用）")
    p.add_argument("--no-code-owner-review", action="store_true",
                   help="ruleset 不要求 Code Owners 审查（默认要求；仍要求 1 个批准）")
    p.add_argument("--app-bypass-mode", choices=["pull_request", "always"], default="pull_request",
                   help="App 在 ruleset 中的 bypass 模式（默认 pull_request：只能在合并 PR 时绕过）")
    p.add_argument("--config", help="配置文件路径")
    p.add_argument("--wait-timeout", type=int, default=180, help="等待模板仓库生成完成的秒数")
    add_mode_args(p)
    return p.parse_args(argv)


# --------------------------------------------------------------------------- 仓库

def ensure_repo(api: Api, org: str, repo: str, template_repo: str, visibility: str, title: str,
                timeout: int) -> dict:
    step(f"仓库 {org}/{repo}")
    existing = api.get(f"repos/{org}/{repo}", default=None)
    if existing:
        skip(f"仓库已存在：{existing['html_url']}")
        return existing
    tpl = api.get(f"repos/{org}/{template_repo}", default=None)
    if tpl is None:
        msg = f"模板仓库 {org}/{template_repo} 不存在或无权访问"
        if api.dry_run:
            warn(msg + "（dry-run 继续）")
        else:
            fail(msg)
    elif not tpl.get("is_template"):
        msg = f"{org}/{template_repo} 不是模板仓库（Settings → Template repository 勾选）"
        if api.dry_run:
            warn(msg)
        else:
            fail(msg)
    api.cli(f"从模板 {org}/{template_repo} 创建仓库 {org}/{repo}（{visibility}）",
            ["repo", "create", f"{org}/{repo}", "--template", f"{org}/{template_repo}", f"--{visibility}",
             "--clone=false", "--description", f"AI-DLC 项目：{title}"])
    if api.dry_run:
        return {"name": repo, "full_name": f"{org}/{repo}", "node_id": "DRYRUN_REPO_NODE", "id": 0,
                "html_url": f"https://github.com/{org}/{repo}", "default_branch": "main"}
    # 模板生成是异步的：等到默认分支上有提交、配置副本可读
    deadline = time.time() + timeout
    while True:
        r = api.get(f"repos/{org}/{repo}", default=None)
        if r:
            try:
                api.rest_raw("GET", f"repos/{org}/{repo}/contents/.github/aidlc/aidlc.config.json")
                done(f"仓库已就绪：{r['html_url']}")
                return r
            except GhError as e:
                if e.status not in (404, 409):
                    raise
        if time.time() > deadline:
            if r:
                warn("等待模板内容超时（未找到 .github/aidlc/aidlc.config.json），继续后续步骤")
                return r
            fail("等待仓库创建超时")
        info("等待模板仓库内容生成 ...")
        # 有意的轮询间隔：GitHub 从模板生成仓库是异步的，循环总时长受 deadline 限制
        time.sleep(REPO_READY_POLL_INTERVAL_S)  # nosemgrep


# --------------------------------------------------------------------------- Project

def ensure_project(api: Api, org: str, org_node_id: str, cfg: dict, title: str, template_title: str,
                   start: dt.date, reset_iterations: bool, prune: bool = False) -> dict:
    step(f"Project「{title}」")
    fresh = False
    found = PO.find_project(api, org, title)
    if found:
        skip(f"Project 已存在：#{found['number']} {found['url']}")
        project = PO.load_project(api, org, found["number"])
    else:
        tpl = PO.find_project(api, org, template_title, template_only=True)
        if tpl:
            info(f"使用模板 Project #{tpl['number']}「{tpl['title']}」")
            project = PO.copy_project(api, org, tpl, org_node_id, title)
        else:
            warn(f"未找到模板 Project「{template_title}」，改为按 config 直接创建（模板里在 UI 配的视图细节如 slice by 不会带上）")
            project = PO.create_project(api, org_node_id, title)
        fresh = True
        if not project.get("_simulated"):
            project = _reload_until_ready(api, org, project["number"])
    if project is None:
        fail("读取 Project 详情失败")

    step("对齐 Status / 字段 / 视图（与 config 比对，只补缺）")
    PO.ensure_status_field(api, project, cfg, prune=prune)
    PO.ensure_custom_fields(api, project, cfg, start, prune=prune)
    if not api.dry_run:
        project = PO.load_project(api, org, project["number"])
    PO.ensure_views(api, org, project, cfg, delete_default=True)

    step("内置 workflows（全部关闭：状态由 Actions 统一管理）")
    PO.remove_builtin_workflows(api, project)

    if fresh or reset_iterations:
        step(f"重置 Bolt 迭代为从 {start} 开始")
        for f in cfg["fields"]:
            if f["type"] != "ITERATION":
                continue
            field = PO.fields_by_name(project).get(f["name"])
            if field is None or field.get("dataType") != "ITERATION":
                continue
            if "configuration" not in field:
                info(f"（dry-run）新建的迭代字段 `{f['name']}` 已从 {start} 开始，无需重置")
                continue
            PO.reset_iteration_field(api, field, f["iteration"], start)
    if project.get("template") and fresh:
        warn("复制出的 Project 仍被标记为模板，可在 Project Settings 中取消（不影响使用）")
    return project


def _reload_until_ready(api: Api, org: str, number: int, tries: int = 5) -> dict | None:
    for i in range(tries):
        p = PO.load_project(api, org, number)
        if p and p["fields"]["nodes"]:
            return p
        time.sleep(2 * (i + 1))
    return PO.load_project(api, org, number)


# --------------------------------------------------------------------------- 仓库设置

def ensure_variables(api: Api, org: str, repo: str, values: dict[str, str]) -> None:
    step("仓库变量")
    for name, value in values.items():
        cur = api.get(f"repos/{org}/{repo}/actions/variables/{name}", default=None)
        if cur and str(cur.get("value")) == str(value):
            skip(f"{name}={value} 已设置")
        elif cur:
            api.write(f"更新仓库变量 {name}={value}（原值 {cur.get('value')}）", "PATCH",
                      f"repos/{org}/{repo}/actions/variables/{name}", {"name": name, "value": str(value)})
        else:
            api.write(f"创建仓库变量 {name}={value}", "POST", f"repos/{org}/{repo}/actions/variables",
                      {"name": name, "value": str(value)})


def ensure_labels(api: Api, org: str, repo: str, cfg: dict) -> None:
    step("标签")
    existing = api.get(f"repos/{org}/{repo}/labels?per_page=100", default=[], paginate=True) or []
    n_create = n_update = 0
    for action, label in P.label_plan(cfg["labels"], existing):
        if action == "skip":
            continue
        if action == "create":
            n_create += 1
            api.write(f"创建标签 {label['name']}", "POST", f"repos/{org}/{repo}/labels", label)
        else:
            n_update += 1
            api.write(f"更新标签 {label['name']}", "PATCH",
                      f"repos/{org}/{repo}/labels/{quote(label['name'], safe='')}",
                      {"new_name": label["name"], "color": label["color"], "description": label["description"]})
    if n_create + n_update == 0:
        skip(f"{len(cfg['labels'])} 个标签都已存在且一致")
    elif not api.dry_run:
        done(f"标签：新建 {n_create}，更新 {n_update}")


def ensure_team_access(api: Api, org: str, repo: str, cfg: dict, permission: str) -> dict[str, dict]:
    """返回 team_key -> team 对象（含 id/node_id）。"""
    step(f"Team 仓库权限（{permission}）")
    info("说明：CODEOWNERS 指定的 team 必须对仓库有写权限，否则其审批不计入代码所有者审查；"
         "业务/PO 需要审批 aidlc-docs/ 下的产物 PR，因此所有 AI-DLC teams 统一给 push。")
    current = {t["slug"]: t.get("permission") for t in (api.get(f"repos/{org}/{repo}/teams", default=[]) or [])}
    rank = {"pull": 0, "triage": 1, "push": 2, "maintain": 3, "admin": 4}
    teams: dict[str, dict] = {}
    for key, t in cfg["teams"].items():
        slug = t["slug"]
        team = api.get(f"orgs/{org}/teams/{slug}", default=None)
        if team is None:
            msg = f"Team `{slug}` 不存在，请先运行 setup_org.py"
            if api.dry_run:
                warn(msg)
                team = {"id": 0, "node_id": None, "slug": slug}
            else:
                warn(msg)
                continue
        teams[key] = team
        have = current.get(slug)
        if have and rank.get(have, -1) >= rank[permission]:
            skip(f"`{slug}` 已有 {have} 权限")
            continue
        api.write(f"授予 `{slug}` 对 {org}/{repo} 的 {permission} 权限", "PUT",
                  f"orgs/{org}/teams/{slug}/repos/{org}/{repo}", {"permission": permission})
    return teams


def ensure_environment(api: Api, org: str, repo: str, cfg: dict, teams: dict[str, dict],
                       prevent_self_review: bool) -> None:
    env = cfg.get("conventions", {}).get("environment", "production")
    step(f"环境 `{env}`（需 {cfg['teams']['release']['slug']} 审批）")
    release = teams.get("release")
    if not release:
        warn("缺少 release team，跳过环境审批人设置")
        return
    ids = [release["id"]]
    existing = api.get(f"repos/{org}/{repo}/environments/{env}", default=None)
    if P.environment_matches(existing, ids, prevent_self_review):
        skip(f"环境 `{env}` 已配置审批人 {release['slug']}")
        return
    api.write(f"创建/更新环境 `{env}`：required reviewers = team {release['slug']}", "PUT",
              f"repos/{org}/{repo}/environments/{env}", P.environment_body(ids, prevent_self_review))
    if not api.dry_run:
        done(f"环境 `{env}` 已配置")


def resolve_app_id(api: Api, org: str, override: int | None) -> int | None:
    if override:
        return override
    var = api.get(f"orgs/{org}/actions/variables/AIDLC_APP_ID", default=None) if not api.offline else None
    if var and str(var.get("value", "")).isdigit():
        return int(var["value"])
    return None


def ensure_ruleset(api: Api, org: str, repo: str, app_id: int | None, code_owner_review: bool = True,
                   bypass_mode: str = "pull_request") -> None:
    step("默认分支 ruleset")
    if app_id is None:
        warn("未知 AIDLC_APP_ID（org 变量不存在或令牌缺 admin:org）：ruleset 不含 App bypass，"
             "/approve 后 App 合并产物 PR 会被“需要 1 个批准”拦住。设置 App 后重跑本脚本即可补上，或用 --app-id")
    body = P.ruleset_body(app_id, code_owner_review=code_owner_review, bypass_mode=bypass_mode)
    rulesets = api.get(f"repos/{org}/{repo}/rulesets?includes_parents=false", default=[]) or []
    mine = next((r for r in rulesets if r.get("name") == body["name"] and r.get("source_type", "Repository")
                 == "Repository"), None)
    if mine:
        full = api.get(f"repos/{org}/{repo}/rulesets/{mine['id']}", default=None) or {}
        if not P.ruleset_differs(full, body):
            skip(f"ruleset `{body['name']}` 已存在且一致")
            return
        api.write(f"更新 ruleset `{body['name']}`", "PUT", f"repos/{org}/{repo}/rulesets/{mine['id']}", body)
    else:
        api.write(f"创建 ruleset `{body['name']}`：PR 必须 1 个批准"
                  + ("（含 Code Owners）" if code_owner_review else "") + "、新推送需重新批准、CI（pytest）必须通过、禁止 force push/删除"
                  + (f"、App {app_id} 可在合并 PR 时 bypass（{bypass_mode}）" if app_id else ""),
                  "POST", f"repos/{org}/{repo}/rulesets", body)
    if not api.dry_run:
        done("ruleset 已就绪")


def verify_app_credentials(api: Api, org: str, repo_id: int | None, app_id: int | None) -> None:
    step("检查 org 级 App 凭据")
    if api.offline:
        info("offline：跳过")
        return
    how = f"运行：python3 bootstrap/setup_app_secrets.py --org {org} --app-id <APP_ID> --key-file <私钥.pem>"
    for kind, name in (("variables", "AIDLC_APP_ID"), ("secrets", "AIDLC_APP_PRIVATE_KEY")):
        try:
            obj = api.rest_raw("GET", f"orgs/{org}/actions/{kind}/{name}")
        except GhError as e:
            if e.is_not_found:
                warn(f"org {kind[:-1]} {name} 不存在。{how}")
            else:
                warn(f"无法读取 org {kind[:-1]} {name}（{e}）；如缺 admin:org scope 请 gh auth refresh -s admin:org")
            continue
        vis = obj.get("visibility")
        if vis == "selected" and repo_id:
            api.write(f"把仓库加入 org {kind[:-1]} {name} 的可见仓库列表", "PUT",
                      f"orgs/{org}/actions/{kind}/{name}/repositories/{repo_id}")
        elif vis == "private":
            warn(f"org {kind[:-1]} {name} 的 visibility=private：public 仓库读不到，请改为 all")
        else:
            skip(f"org {kind[:-1]} {name} 已存在（visibility={vis}）")
    if app_id:
        try:
            inst = api.rest_raw("GET", f"orgs/{org}/installations")
            mine = next((i for i in inst.get("installations", []) if i.get("app_id") == app_id), None)
            if not mine:
                warn(f"GitHub App {app_id} 尚未安装到 org {org}")
            elif mine.get("repository_selection") != "all":
                warn(f"GitHub App 只安装到选定仓库：请在 https://github.com/organizations/{org}/settings/installations/"
                     f"{mine['id']} 把新仓库加进去")
            else:
                skip("GitHub App 已安装到 All repositories")
        except GhError as e:
            info(f"无法检查 App 安装情况（{e}）")


def fix_codeowners(api: Api, org: str, repo: str) -> None:
    step("CODEOWNERS 中的 org 名")
    if org.lower() == SOURCE_ORG_IN_TEMPLATE:
        skip(f"org 与模板一致（{SOURCE_ORG_IN_TEMPLATE}），无需替换")
        return
    path = ".github/CODEOWNERS"
    f = api.get(f"repos/{org}/{repo}/contents/{path}", default=None)
    if not f:
        if api.dry_run:
            api.write(f"（若存在）把 {path} 中的 @{SOURCE_ORG_IN_TEMPLATE}/ 替换为 @{org}/", "PUT",
                      f"repos/{org}/{repo}/contents/{path}")
        else:
            warn(f"{path} 不存在，跳过")
        return
    text = base64.b64decode(f["content"]).decode("utf-8")
    new = P.rewrite_codeowners(text, SOURCE_ORG_IN_TEMPLATE, org)
    if new == text:
        skip(f"{path} 中没有 @{SOURCE_ORG_IN_TEMPLATE}/，无需替换")
        return
    api.write(f"提交 {path}：@{SOURCE_ORG_IN_TEMPLATE}/ → @{org}/", "PUT", f"repos/{org}/{repo}/contents/{path}",
              {"message": f"chore(aidlc): CODEOWNERS 使用 org {org}",
               "content": base64.b64encode(new.encode("utf-8")).decode("ascii"), "sha": f["sha"]})
    if not api.dry_run:
        done(f"{path} 已更新")


# --------------------------------------------------------------------------- main

def main(argv=None) -> int:
    args = parse_args(argv)
    api = api_from_args(args)
    try:
        cfg = C.load_config(args.config)
    except C.ConfigError as e:
        fail(str(e))
    agents = C.option_values(C.field_by_key(cfg, "ai_agent"))
    if args.ai_agent not in agents:
        fail(f"--ai-agent 必须是 {sorted(agents)} 之一")
    start = dt.date.fromisoformat(args.start_date) if args.start_date else dt.date.today()
    org = args.org
    template_repo = args.template_repo or C.template_repo_name(cfg)
    template_title = args.template_project or C.template_project_title(cfg)

    step("预检")
    api.check_prereqs(("project",))
    org_obj = PO.get_org(api, org)
    plan_name = (org_obj.get("plan") or {}).get("name")
    if plan_name == "free" and args.visibility != "public":
        warn("GitHub Free 计划下 private 仓库不支持 rulesets 与环境 required reviewers，建议 --visibility public")

    repo = ensure_repo(api, org, args.repo, template_repo, args.visibility, args.title, args.wait_timeout)
    project = ensure_project(api, org, org_obj["node_id"], cfg, args.title, template_title, start,
                             args.reset_iterations, args.prune_options)

    step("关联仓库")
    PO.link_repository(api, project, repo["node_id"], repo["full_name"])

    ensure_variables(api, org, args.repo, {
        "AIDLC_PROJECT_OWNER": org,
        "AIDLC_PROJECT_NUMBER": str(project["number"]),
        "AIDLC_AI_AGENT": args.ai_agent,
    })
    ensure_labels(api, org, args.repo, cfg)
    teams = ensure_team_access(api, org, args.repo, cfg, args.team_permission)

    step(f"Project 协作者（teams，{args.project_team_role}）")
    PO.set_team_collaborators(api, project, {t["slug"]: t.get("node_id") for t in teams.values()},
                              args.project_team_role)

    ensure_environment(api, org, args.repo, cfg, teams, not args.allow_self_review)
    app_id = resolve_app_id(api, org, args.app_id)
    ensure_ruleset(api, org, args.repo, app_id, not args.no_code_owner_review, args.app_bypass_mode)
    verify_app_credentials(api, org, repo.get("id"), app_id)
    fix_codeowners(api, org, args.repo)

    print("\n================ 新项目就绪 ================")
    print(f"仓库      ：{repo['html_url']}")
    print(f"Project   ：{project.get('url')}（#{project.get('number')}）")
    print(f"AI Agent  ：{args.ai_agent}（仓库变量 AIDLC_AI_AGENT）")
    print(f"提交 Intent：{repo['html_url']}/issues/new/choose")
    print(f"Actions   ：{repo['html_url']}/actions")
    print("提示：确认 Project 的内置 workflows 已全部关闭、视图细节（slice by 等）按 docs/playbook.md 的 UI 清单检查。")
    print("=============================================")
    print_warning_summary()
    return 0


if __name__ == "__main__":
    sys.exit(main())
