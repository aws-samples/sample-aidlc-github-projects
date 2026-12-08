"""纯函数：根据 config 与现状，构造 GitHub API 请求体 / 变更计划。便于单元测试，无网络。"""

from __future__ import annotations

import datetime as dt
from typing import Any

# --------------------------------------------------------------------------- 单选选项


def status_options(cfg: dict) -> list[dict]:
    return [{"name": s["name"], "color": s["color"], "description": s.get("description", "")}
            for s in cfg["statuses"]]


def field_options(field: dict) -> list[dict]:
    out = []
    for o in field.get("options", []):
        desc = o.get("description")
        if desc is None:
            desc = f"value={o['value']}" if "value" in o else ""
        out.append({"name": o["name"], "color": o["color"], "description": desc})
    return out


def merge_single_select_options(desired: list[dict], existing: list[dict], prune: bool = False
                                ) -> tuple[list[dict], bool, list[str]]:
    """构造 updateProjectV2Field 的 singleSelectOptions。

    updateProjectV2Field 是“整体覆盖”语义：没带上的旧选项会被删除，已有 item 上该值被清空。
    因此：同名选项带上原 `id`（保留 item 上的值）；config 里没有的旧选项默认保留在末尾（prune=True 才删除）。
    返回 (options_input, changed, notes)
    """
    by_name = {o["name"]: o for o in existing}
    out: list[dict] = []
    notes: list[str] = []
    for d in desired:
        item = {"name": d["name"], "color": d["color"], "description": d.get("description", "")}
        if d["name"] in by_name:
            item["id"] = by_name[d["name"]]["id"]
        out.append(item)
    desired_names = {d["name"] for d in desired}
    extras = [o for o in existing if o["name"] not in desired_names]
    for o in extras:
        if prune:
            notes.append(f"删除 config 中没有的选项 `{o['name']}`（已有 item 上的该值会被清空）")
        else:
            notes.append(f"保留 config 中没有的旧选项 `{o['name']}`（如需删除请加 --prune-options）")
            out.append({"id": o["id"], "name": o["name"], "color": o.get("color", "GRAY"),
                        "description": o.get("description") or ""})
    current = [(o["name"], o.get("color"), o.get("description") or "") for o in existing]
    target = [(o["name"], o["color"], o["description"]) for o in out]
    return out, current != target, notes


# --------------------------------------------------------------------------- 迭代（Bolt）


def iteration_configuration(start: dt.date, duration: int, count: int, title_prefix: str,
                            existing: list[dict] | None = None) -> dict:
    """ProjectV2IterationFieldConfigurationInput：N 个连续迭代，标题 'Bolt 1..N'。

    existing：已有迭代（含 completedIterations），按标题匹配并带上 id，避免 item 上的 Bolt 值丢失。
    """
    by_title = {e["title"]: e for e in (existing or [])}
    iters = []
    for i in range(count):
        title = f"{title_prefix}{i + 1}"
        it = {"title": title, "startDate": (start + dt.timedelta(days=i * duration)).isoformat(),
              "duration": duration}
        if title in by_title and by_title[title].get("id"):
            it["id"] = by_title[title]["id"]
        iters.append(it)
    return {"startDate": start.isoformat(), "duration": duration, "iterations": iters}


def iteration_matches(cfg_iter: dict, existing_conf: dict | None, start: dt.date | None = None) -> bool:
    """已有迭代配置是否与 config 一致（数量/时长/标题；给了 start 时还比较起始日期）。"""
    if not existing_conf:
        return False
    all_iters = sorted((existing_conf.get("completedIterations") or []) + (existing_conf.get("iterations") or []),
                       key=lambda x: x["startDate"])
    want_titles = [f"{cfg_iter['title_prefix']}{i + 1}" for i in range(cfg_iter["count"])]
    if [i["title"] for i in all_iters] != want_titles:
        return False
    if any(i.get("duration") != cfg_iter["duration_days"] for i in all_iters):
        return False
    if start is not None and all_iters and all_iters[0]["startDate"] != start.isoformat():
        return False
    return True


# --------------------------------------------------------------------------- 视图


def view_rest_body(view: dict, field_ids: dict[str, Any]) -> tuple[dict, list[str]]:
    """REST POST /orgs/{org}/projectsV2/{n}/views 的请求体。field_ids：字段名 -> 数字 id（databaseId）。"""
    notes: list[str] = []
    layout = view["layout"].lower()
    body: dict[str, Any] = {"name": view["name"], "layout": layout}
    if view.get("filter"):
        body["filter"] = view["filter"]
    if layout != "roadmap" and view.get("visible_fields"):
        ids = []
        for name in view["visible_fields"]:
            if name in field_ids:
                ids.append(field_ids[name])
            else:
                notes.append(f"视图 `{view['name']}`：找不到字段 `{name}`，visible_fields 中跳过")
        if ids:
            body["visible_fields"] = ids
    elif layout == "roadmap" and view.get("visible_fields"):
        notes.append(f"视图 `{view['name']}` 是 Roadmap，API 不支持 visible_fields，需在 UI 里调整")
    for attr in ("group_by", "vertical_group_by"):
        name = view.get(attr)
        if not name:
            continue
        if attr == "vertical_group_by" and layout != "board":
            notes.append(f"视图 `{view['name']}` 不是 Board，忽略 vertical_group_by")
            continue
        if name in field_ids:
            body[attr] = [field_ids[name]]
        else:
            notes.append(f"视图 `{view['name']}`：找不到 {attr} 字段 `{name}`，需在 UI 里设置")
    return body, notes


GRAPHQL_LAYOUT = {"table": "TABLE_LAYOUT", "board": "BOARD_LAYOUT", "roadmap": "ROADMAP_LAYOUT"}


# --------------------------------------------------------------------------- 团队 / 成员


def team_body(team_cfg: dict, privacy: str = "closed") -> dict:
    """POST /orgs/{org}/teams。

    GitHub 根据 name 自动生成 slug（中文会被丢弃），而 Actions 按 config 里的 slug 校验成员，
    所以 team 的 name 用 slug，中文显示名放在 description。
    """
    return {
        "name": team_cfg["slug"],
        "description": f"{team_cfg['name']}（AI-DLC 角色：{team_cfg.get('role_label', '')}）",
        "privacy": privacy,
    }


def members_plan(members_file: dict, cfg: dict) -> tuple[dict[str, list[str]], list[str]]:
    """校验 members 文件：{"teams": {"business": ["user"], ...}}，返回 (team_key -> users, errors)。"""
    errors = []
    teams = members_file.get("teams", {})
    out: dict[str, list[str]] = {}
    for k, users in teams.items():
        if k not in cfg["teams"]:
            errors.append(f"members 文件里的 team `{k}` 不在 config.teams 中（可选：{', '.join(cfg['teams'])}）")
            continue
        if not isinstance(users, list) or not all(isinstance(u, str) and u for u in users):
            errors.append(f"members 文件 teams.{k} 必须是用户名列表")
            continue
        out[k] = list(dict.fromkeys(users))
    return out, errors


# --------------------------------------------------------------------------- Issue types / labels


def issue_type_plan(desired: list[dict], existing: list[dict]) -> tuple[list[dict], list[dict], list[str]]:
    """返回 (要创建的 POST body 列表, 已存在的, 差异提示)。名称大小写不敏感匹配。"""
    by_name = {e["name"].lower(): e for e in existing}
    create, exist, notes = [], [], []
    for d in desired:
        e = by_name.get(d["name"].lower())
        if e is None:
            body = {"name": d["name"], "is_enabled": True}
            if d.get("description"):
                body["description"] = d["description"]
            if d.get("color"):
                body["color"] = d["color"]
            create.append(body)
        else:
            exist.append(e)
            if d.get("color") and e.get("color") != d["color"]:
                notes.append(f"Issue Type `{e['name']}` 已存在，颜色 {e.get('color')} 与 config {d['color']} 不同（未修改）")
            if not e.get("is_enabled", True):
                notes.append(f"Issue Type `{e['name']}` 已存在但被禁用，请在 org 设置中启用")
    return create, exist, notes


def label_plan(desired: list[dict], existing: list[dict]) -> list[tuple[str, dict]]:
    """返回 [(action, label)]，action ∈ create/update/skip。"""
    by_name = {e["name"].lower(): e for e in existing}
    out = []
    for d in desired:
        want = {"name": d["name"], "color": d["color"].lower(), "description": d.get("description", "")}
        e = by_name.get(d["name"].lower())
        if e is None:
            out.append(("create", want))
        elif (e.get("color", "").lower(), e.get("description") or "", e["name"]) != \
                (want["color"], want["description"], want["name"]):
            out.append(("update", want))
        else:
            out.append(("skip", want))
    return out


# --------------------------------------------------------------------------- 仓库保护


RULESET_NAME = "aidlc-default-branch"
GITHUB_ACTIONS_APP_ID = 15368  # required status check 的来源：GitHub Actions
REQUIRED_CHECKS = ("pytest",)  # project-template/.github/workflows/ci.yml 的 job 名


def ruleset_body(app_id: int | None, approvals: int = 1, code_owner_review: bool = True,
                 name: str = RULESET_NAME, bypass_mode: str = "pull_request",
                 required_checks: tuple[str, ...] = REQUIRED_CHECKS) -> dict:
    """默认分支 ruleset：所有 PR 必须 1 个人工批准（+ Code Owners）且 CI 通过、禁止 force push、禁止删除。

    - 新推送会让已有批准失效（dismiss_stale_reviews_on_push），且最后一次推送必须由推送者以外的人批准
      （require_last_push_approval）：批准之后追加的提交不会被一起合并。

    设计（有意为之）：
    - 文档 Gate（立项/需求/设计）的审批 = 角色 team 成员在 Intent 上评论 /approve（gate-command.yml 校验 team），
      通过后由 App（aidlc-bot）squash merge 产物 PR —— 这一步没有 PR review，所以 App 必须是 bypass actor。
    - 代码 Gate 的审批 = 开发负责人对代码 PR 的 PR review（AI PR 由 App 署名，人可以批准）。
    bypass_mode="pull_request"：App 只能在合并 PR 时绕过规则，不能直接 push 默认分支。
    """
    body: dict[str, Any] = {
        "name": name,
        "target": "branch",
        "enforcement": "active",
        "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
        "bypass_actors": [],
        "rules": [
            {"type": "pull_request", "parameters": {
                "required_approving_review_count": approvals,
                "dismiss_stale_reviews_on_push": True,
                "require_code_owner_review": code_owner_review,
                "require_last_push_approval": True,
                "required_review_thread_resolution": False,
                "allowed_merge_methods": ["squash", "merge", "rebase"],
            }},
            {"type": "non_fast_forward"},
            {"type": "deletion"},
        ],
    }
    if required_checks:
        body["rules"].append({"type": "required_status_checks", "parameters": {
            "strict_required_status_checks_policy": False,
            "do_not_enforce_on_create": False,
            "required_status_checks": [{"context": c, "integration_id": GITHUB_ACTIONS_APP_ID} for c in required_checks],
        }})
    if app_id:
        body["bypass_actors"].append({"actor_id": int(app_id), "actor_type": "Integration", "bypass_mode": bypass_mode})
    return body


def ruleset_differs(existing: dict, desired: dict) -> bool:
    def norm(r: dict) -> Any:
        rules = sorted(((x["type"], tuple(sorted((x.get("parameters") or {}).items(), key=str)))
                        for x in r.get("rules", [])), key=str)
        bypass = sorted((b.get("actor_id"), b.get("actor_type"), b.get("bypass_mode"))
                        for b in r.get("bypass_actors") or [])
        return (r.get("enforcement"), r.get("target"), r.get("conditions"), str(rules), bypass)
    return norm(existing) != norm(desired)


def environment_body(team_ids: list[int], prevent_self_review: bool = True) -> dict:
    """PUT /repos/{o}/{r}/environments/production。"""
    return {
        "wait_timer": 0,
        "prevent_self_review": prevent_self_review,
        "reviewers": [{"type": "Team", "id": int(t)} for t in team_ids],
        "deployment_branch_policy": None,
    }


def environment_matches(existing: dict | None, team_ids: list[int], prevent_self_review: bool) -> bool:
    if not existing:
        return False
    have_ids, have_psr = set(), False
    for rule in existing.get("protection_rules", []):
        if rule.get("type") == "required_reviewers":
            have_psr = bool(rule.get("prevent_self_review"))
            for r in rule.get("reviewers", []):
                if r.get("type") == "Team":
                    have_ids.add((r.get("reviewer") or {}).get("id"))
    return have_ids == set(team_ids) and have_psr == prevent_self_review


# --------------------------------------------------------------------------- CODEOWNERS


def rewrite_codeowners(text: str, old_org: str, new_org: str) -> str:
    if old_org.lower() == new_org.lower():
        return text
    return text.replace(f"@{old_org}/", f"@{new_org}/")


# --------------------------------------------------------------------------- 导出


def _names(conn: dict | None) -> list[str]:
    return [n.get("name") for n in ((conn or {}).get("nodes") or []) if n and n.get("name")]


def export_project(project: dict) -> dict:
    """把 GraphQL 读到的 Project 转成接近 config 的结构，方便回写 config。"""
    fields, status = [], None
    for f in project["fields"]["nodes"]:
        if not f:
            continue
        t = f.get("dataType")
        rec: dict[str, Any] = {"name": f["name"], "type": t}
        if t == "SINGLE_SELECT":
            rec["options"] = [{"name": o["name"], "color": o["color"],
                               **({"description": o["description"]} if o.get("description") else {})}
                              for o in f.get("options", [])]
        if t == "ITERATION":
            conf = f.get("configuration") or {}
            all_it = sorted((conf.get("completedIterations") or []) + (conf.get("iterations") or []),
                            key=lambda x: x["startDate"])
            rec["iteration"] = {"duration_days": conf.get("duration"), "count": len(all_it),
                                "iterations": [{"title": i["title"], "startDate": i["startDate"],
                                                "duration": i["duration"]} for i in all_it]}
        if f["name"] == "Status":
            status = rec
        elif t in ("TEXT", "NUMBER", "DATE", "SINGLE_SELECT", "ITERATION", "MULTI_SELECT"):
            fields.append(rec)
    views = []
    for v in sorted(project["views"]["nodes"], key=lambda x: x.get("number", 0)):
        layout = (v.get("layout") or "").replace("_LAYOUT", "")
        rec = {"name": v["name"], "layout": layout, "filter": v.get("filter") or ""}
        vg = _names(v.get("verticalGroupByFields"))
        gb = _names(v.get("groupByFields"))
        if vg:
            rec["vertical_group_by"] = vg[0]
        if gb:
            rec["group_by"] = gb[0]
        sb = [[(n.get("field") or {}).get("name"), (n.get("direction") or "").lower()]
              for n in ((v.get("sortByFields") or {}).get("nodes") or [])]
        if sb:
            rec["sort_by"] = sb
        rec["visible_fields"] = _names(v.get("fields"))
        views.append(rec)
    return {
        "project": {"title": project.get("title"), "number": project.get("number"), "url": project.get("url"),
                    "template": project.get("template")},
        "statuses": (status or {}).get("options", []),
        "fields": fields,
        "views": views,
        "workflows": [{"name": w["name"], "enabled": w["enabled"]}
                      for w in ((project.get("workflows") or {}).get("nodes") or [])],
    }


def compare_export_to_config(exp: dict, cfg: dict) -> list[str]:
    """列出线上 Project 与 config 的差异（中文）。"""
    diffs: list[str] = []
    want_status = [(s["name"], s["color"]) for s in cfg["statuses"]]
    have_status = [(s["name"], s["color"]) for s in exp["statuses"]]
    if want_status != have_status:
        missing = [n for n, _ in want_status if n not in {h for h, _ in have_status}]
        extra = [n for n, _ in have_status if n not in {w for w, _ in want_status}]
        diffs.append(f"Status 选项不一致：缺少 {missing}，多出 {extra}" if (missing or extra)
                     else "Status 选项的顺序或颜色与 config 不同")
    have_fields = {f["name"]: f for f in exp["fields"]}
    for f in cfg["fields"]:
        h = have_fields.get(f["name"])
        if h is None:
            diffs.append(f"缺少字段 `{f['name']}`")
            continue
        if h["type"] != f["type"]:
            diffs.append(f"字段 `{f['name']}` 类型：线上 {h['type']} / config {f['type']}")
        if f["type"] == "SINGLE_SELECT":
            w = [(o["name"], o["color"]) for o in f["options"]]
            hv = [(o["name"], o["color"]) for o in h.get("options", [])]
            if w != hv:
                diffs.append(f"字段 `{f['name']}` 选项：线上 {[n for n, _ in hv]} / config {[n for n, _ in w]}（或颜色/顺序不同）")
        if f["type"] == "ITERATION":
            hi = h.get("iteration") or {}
            if hi.get("duration_days") != f["iteration"]["duration_days"] or hi.get("count") != f["iteration"]["count"]:
                diffs.append(f"字段 `{f['name']}` 迭代：线上 {hi.get('count')}×{hi.get('duration_days')}天 / "
                             f"config {f['iteration']['count']}×{f['iteration']['duration_days']}天")
    cfg_names = {f["name"] for f in cfg["fields"]}
    for n in have_fields:
        if n not in cfg_names:
            diffs.append(f"线上多出字段 `{n}`（可考虑加入 config.fields）")
    have_views = {v["name"]: v for v in exp["views"]}
    for v in cfg["views"]:
        h = have_views.get(v["name"])
        if h is None:
            diffs.append(f"缺少视图 `{v['name']}`")
            continue
        for attr in ("layout", "filter", "group_by", "vertical_group_by"):
            if (v.get(attr) or "") != (h.get(attr) or ""):
                diffs.append(f"视图 `{v['name']}`.{attr}：线上 `{h.get(attr) or ''}` / config `{v.get(attr) or ''}`")
    for n in have_views:
        if n not in {v["name"] for v in cfg["views"]}:
            diffs.append(f"线上多出视图 `{n}`")
    return diffs
