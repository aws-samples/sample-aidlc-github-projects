"""org Project（Projects v2）相关操作：查找/创建/复制、Status 与自定义字段、视图、模板、仓库关联。

被 setup_org.py（建模板 Project）和 new_project.py（复制模板/兜底按 config 重建）共用。
所有函数都是幂等的：先读现状，再只做缺失/不一致的部分。
"""

from __future__ import annotations

import datetime as dt
import time
from typing import Any

import payloads as P
from gh import Api, GhError, done, info, skip, warn

COPY_RECHECK_WAIT_S = 10  # copyProjectV2 超时后，等服务端完成再按标题查重，避免重复复制

# --------------------------------------------------------------------------- GraphQL

FIELD_SELECTION = """
  __typename
  ... on ProjectV2FieldCommon { id databaseId name dataType }
  ... on ProjectV2SingleSelectField { options { id name color description } }
  ... on ProjectV2IterationField {
    configuration { startDay duration
      iterations { id title startDate duration }
      completedIterations { id title startDate duration } } }
"""

Q_PROJECT = """
query($org: String!, $number: Int!) {
  organization(login: $org) {
    projectV2(number: $number) {
      id number title url template closed public shortDescription
      fields(first: 100) { nodes { %s } }
      views(first: 50) { nodes { id number name layout filter
        fields(first: 50) { nodes { ... on ProjectV2FieldCommon { name } } }
        groupByFields(first: 5) { nodes { ... on ProjectV2FieldCommon { name } } }
        verticalGroupByFields(first: 5) { nodes { ... on ProjectV2FieldCommon { name } } }
        sortByFields(first: 5) { nodes { direction field { ... on ProjectV2FieldCommon { name } } } } } }
      repositories(first: 100) { nodes { id nameWithOwner } }
    }
  }
}
""" % FIELD_SELECTION

# workflows 单独查询：非项目管理员读取会报 “You do not have permission to access workflows”
Q_WORKFLOWS = """
query($org: String!, $number: Int!) {
  organization(login: $org) {
    projectV2(number: $number) { workflows(first: 50) { nodes { id name enabled number } } }
  }
}
"""

# 不用 projectsV2(query:) 搜索（中文标题的全文检索不可靠，搜不到会导致重复创建），而是分页列出后精确匹配标题
Q_FIND_PROJECTS = """
query($org: String!, $after: String) {
  organization(login: $org) {
    projectsV2(first: 100, after: $after) {
      nodes { id number title url template closed }
      pageInfo { hasNextPage endCursor }
    }
  }
}
"""

M_CREATE_PROJECT = """
mutation($input: CreateProjectV2Input!) {
  createProjectV2(input: $input) { projectV2 { id number title url } }
}
"""

M_COPY_PROJECT = """
mutation($input: CopyProjectV2Input!) {
  copyProjectV2(input: $input) { projectV2 { id number title url } }
}
"""

M_CREATE_FIELD = """
mutation($input: CreateProjectV2FieldInput!) {
  createProjectV2Field(input: $input) { projectV2Field { %s } }
}
""" % FIELD_SELECTION

M_UPDATE_FIELD = """
mutation($input: UpdateProjectV2FieldInput!) {
  updateProjectV2Field(input: $input) { projectV2Field { %s } }
}
""" % FIELD_SELECTION

M_CREATE_VIEW = """
mutation($input: CreateProjectV2ViewInput!) {
  createProjectV2View(input: $input) { projectV2View { id number name } }
}
"""

M_UPDATE_VIEW = """
mutation($input: UpdateProjectV2ViewInput!) {
  updateProjectV2View(input: $input) { projectV2View { id number name } }
}
"""

M_DELETE_VIEW = """
mutation($input: DeleteProjectV2ViewInput!) {
  deleteProjectV2View(input: $input) { clientMutationId }
}
"""

M_MARK_TEMPLATE = """
mutation($input: MarkProjectV2AsTemplateInput!) {
  markProjectV2AsTemplate(input: $input) { projectV2 { id template } }
}
"""

M_LINK_REPO = """
mutation($input: LinkProjectV2ToRepositoryInput!) {
  linkProjectV2ToRepository(input: $input) { repository { id } }
}
"""

M_DELETE_WORKFLOW = """
mutation($input: DeleteProjectV2WorkflowInput!) {
  deleteProjectV2Workflow(input: $input) { deletedWorkflowId }
}
"""

M_COLLABORATORS = """
mutation($input: UpdateProjectV2CollaboratorsInput!) {
  updateProjectV2Collaborators(input: $input) { clientMutationId }
}
"""

# 新建 Project 时 GitHub 自带的字段/视图（dry-run 模拟用）
_DEFAULT_FIELDS = [
    ("Title", "TITLE"), ("Assignees", "ASSIGNEES"), ("Status", "SINGLE_SELECT"), ("Labels", "LABELS"),
    ("Linked pull requests", "LINKED_PULL_REQUESTS"), ("Milestone", "MILESTONE"), ("Repository", "REPOSITORY"),
    ("Reviewers", "REVIEWERS"), ("Parent issue", "PARENT_ISSUE"), ("Sub-issues progress", "SUB_ISSUES_PROGRESS"),
]

# 新建 Project 的内置 workflows（dry-run 模拟用；默认开启的是 Item closed / Pull request merged）
_DEFAULT_WORKFLOWS = [
    ("Item added to project", False), ("Item reopened", False), ("Item closed", True),
    ("Code changes requested", False), ("Code review approved", False), ("Pull request merged", True),
    ("Auto-archive items", False), ("Auto-add to project", False), ("Auto-close issue", False),
]


def simulated_new_project(api: Api, title: str) -> dict:
    fields = []
    for i, (n, t) in enumerate(_DEFAULT_FIELDS):
        f: dict[str, Any] = {"id": api.fake_id("FIELD"), "databaseId": f"<{n}>", "name": n, "dataType": t}
        if n == "Status":
            f["options"] = [{"id": f"opt{j}", "name": o, "color": c, "description": ""}
                            for j, (o, c) in enumerate([("Todo", "GREEN"), ("In Progress", "YELLOW"),
                                                        ("Done", "PURPLE")])]
        fields.append(f)
    return {"id": api.fake_id("PROJECT"), "number": "<新编号>", "title": title, "url": "<新 Project URL>",
            "template": False, "fields": {"nodes": fields},
            "views": {"nodes": [{"id": api.fake_id("VIEW"), "number": 1, "name": "View 1", "layout": "TABLE_LAYOUT"}]},
            "workflows": {"nodes": [{"id": api.fake_id("WF"), "name": n, "enabled": e, "number": i + 1}
                                    for i, (n, e) in enumerate(_DEFAULT_WORKFLOWS)]},
            "repositories": {"nodes": []}, "_simulated": True}


# --------------------------------------------------------------------------- 读


def get_org(api: Api, org: str) -> dict:
    data = api.get(f"orgs/{org}", default=None)
    if data is None:
        if api.offline:
            return {"login": org, "node_id": "DRYRUN_ORG_NODE", "id": 0, "plan": {"name": "unknown"}}
        raise SystemExit(f"[错误] 找不到 org `{org}` 或无权访问")
    return data


def load_project(api: Api, org: str, number: int) -> dict | None:
    if isinstance(number, str):  # dry-run 的占位编号
        return None
    data = api.query(Q_PROJECT, {"org": org, "number": int(number)}, default=None)
    if not data:
        return None
    project = (data.get("organization") or {}).get("projectV2")
    if project is not None:
        try:
            wf = api.query(Q_WORKFLOWS, {"org": org, "number": int(number)}, default=None)
            project["workflows"] = ((wf or {}).get("organization") or {}).get("projectV2", {}).get("workflows") \
                or {"nodes": []}
        except GhError as e:
            warn(f"无法读取 Project 内置 workflows（{e}）；需要 Project 管理员权限")
            project["workflows"] = {"nodes": [], "unreadable": True}
    return project


def find_project(api: Api, org: str, title: str, *, template_only: bool = False) -> dict | None:
    nodes: list[dict] = []
    after = None
    for _ in range(20):  # 最多 2000 个 Project
        data = api.query(Q_FIND_PROJECTS, {"org": org, "after": after}, default=None)
        if not data:
            break
        conn = (data.get("organization") or {}).get("projectsV2") or {}
        nodes += conn.get("nodes") or []
        if not (conn.get("pageInfo") or {}).get("hasNextPage"):
            break
        after = conn["pageInfo"]["endCursor"]
    matches = [n for n in nodes if n and n["title"] == title and not n.get("closed")]
    if template_only:
        matches = [n for n in matches if n.get("template")] or matches
    if len(matches) > 1:
        warn(f"有 {len(matches)} 个同名 Project `{title}`，使用编号最小的 #{min(m['number'] for m in matches)}")
    return min(matches, key=lambda m: m["number"]) if matches else None


def fields_by_name(project: dict) -> dict[str, dict]:
    return {f["name"]: f for f in project["fields"]["nodes"] if f and f.get("name")}


# --------------------------------------------------------------------------- 写


def create_project(api: Api, owner_id: str, title: str) -> dict:
    res = api.mutate(f"创建 org Project「{title}」", M_CREATE_PROJECT,
                     {"input": {"ownerId": owner_id, "title": title}})
    if res is None:
        return simulated_new_project(api, title)
    p = res["createProjectV2"]["projectV2"]
    done(f"已创建 Project #{p['number']}：{p['url']}")
    return p


def copy_project(api: Api, org: str, template: dict, owner_id: str, title: str) -> dict:
    try:
        res = api.mutate(f"从模板 Project #{template['number']}「{template['title']}」复制出「{title}」（不含 draft issues）",
                         M_COPY_PROJECT,
                         {"input": {"projectId": template["id"], "ownerId": owner_id, "title": title,
                                    "includeDraftIssues": False}})
    except GhError as e:
        # 复制大型 Project 偶尔超时但服务端已完成：先按标题查，避免重复复制
        warn(f"复制 Project 返回错误（{e}），等待 {COPY_RECHECK_WAIT_S}s 后按标题检查是否已复制成功")
        time.sleep(COPY_RECHECK_WAIT_S)  # nosemgrep  # 有意的等待：给服务端完成复制的时间，再查重
        existing = find_project(api, org, title)
        if existing:
            done(f"复制实际已成功：Project #{existing['number']}")
            return existing
        raise
    if res is None:
        sim = simulated_new_project(api, title)
        full = load_project(api, org, template["number"])
        if full:  # 复制后的字段/视图与模板一致
            sim["fields"] = full["fields"]
            sim["views"] = full["views"]
            sim["workflows"] = full["workflows"]
        return sim
    p = res["copyProjectV2"]["projectV2"]
    done(f"已复制出 Project #{p['number']}：{p['url']}")
    return p


def ensure_status_field(api: Api, project: dict, cfg: dict, prune: bool = False) -> None:
    status = fields_by_name(project).get("Status")
    if status is None or status.get("dataType") != "SINGLE_SELECT":
        warn("Project 中没有单选字段 `Status`（异常），跳过 Status 选项设置")
        return
    desired = P.status_options(cfg)
    if _only_default_status(status):
        prune = True  # 新建 Project 自带的 Todo/In Progress/Done：直接覆盖，不保留
    opts, changed, notes = P.merge_single_select_options(desired, status.get("options", []), prune=prune)
    if not changed:
        skip(f"Status 已有 {len(desired)} 个选项且与 config 一致")
        return
    for n in notes:
        info(f"Status：{n}")
    res = api.mutate(f"覆盖 Status 选项为 config.statuses（{len(desired)} 列）", M_UPDATE_FIELD,
                     {"input": {"fieldId": status["id"], "singleSelectOptions": opts}})
    if res is not None:
        status.update(res["updateProjectV2Field"]["projectV2Field"])
        done(f"Status 选项已更新为 {len(desired)} 列")


def _only_default_status(status: dict) -> bool:
    return {o["name"] for o in status.get("options", [])} <= {"Todo", "In Progress", "Done"}


def ensure_custom_fields(api: Api, project: dict, cfg: dict, start: dt.date, *, prune: bool = False,
                         reset_iterations: bool = False) -> None:
    existing = fields_by_name(project)
    nodes = project["fields"]["nodes"]
    for f in cfg["fields"]:
        name, ftype = f["name"], f["type"]
        have = existing.get(name)
        if have is not None and have.get("dataType") != ftype:
            warn(f"字段 `{name}` 已存在但类型是 {have.get('dataType')}（config 为 {ftype}），未修改。请手工处理")
            continue
        if have is None:
            inp: dict[str, Any] = {"projectId": project["id"], "dataType": ftype, "name": name}
            if ftype == "SINGLE_SELECT":
                inp["singleSelectOptions"] = P.field_options(f)
            if ftype == "ITERATION":
                it = f["iteration"]
                inp["iterationConfiguration"] = P.iteration_configuration(
                    start, it["duration_days"], it["count"], it["title_prefix"])
            res = api.mutate(f"创建字段 `{name}`（{ftype}）", M_CREATE_FIELD, {"input": inp})
            if res is None:
                nodes.append({"id": api.fake_id("FIELD"), "databaseId": f"<{name}>", "name": name, "dataType": ftype})
            else:
                nodes.append(res["createProjectV2Field"]["projectV2Field"])
                done(f"已创建字段 `{name}`")
            continue
        # 已存在：单选比对选项、迭代按需重置
        if ftype == "SINGLE_SELECT":
            opts, changed, notes = P.merge_single_select_options(P.field_options(f), have.get("options", []), prune)
            if not changed:
                skip(f"字段 `{name}` 已存在且选项一致")
                continue
            for n in notes:
                info(f"`{name}`：{n}")
            res = api.mutate(f"更新字段 `{name}` 的选项（保留已有选项 id）", M_UPDATE_FIELD,
                             {"input": {"fieldId": have["id"], "singleSelectOptions": opts}})
            if res is not None:
                have.update(res["updateProjectV2Field"]["projectV2Field"])
                done(f"字段 `{name}` 选项已更新")
        elif ftype == "ITERATION":
            it = f["iteration"]
            conf = have.get("configuration")
            if reset_iterations:
                reset_iteration_field(api, have, it, start)
            elif P.iteration_matches(it, conf):
                skip(f"迭代字段 `{name}` 已存在（{it['count']} 个 × {it['duration_days']} 天）")
            else:
                warn(f"迭代字段 `{name}` 已存在但与 config 不一致；如需按 config 重置，请加 --reset-iterations")
        else:
            skip(f"字段 `{name}`（{ftype}）已存在")


def reset_iteration_field(api: Api, field: dict, it_cfg: dict, start: dt.date) -> None:
    conf = field.get("configuration") or {}
    if P.iteration_matches(it_cfg, conf, start):
        skip(f"迭代字段 `{field['name']}` 已从 {start} 开始，无需重置")
        return
    existing = (conf.get("completedIterations") or []) + (conf.get("iterations") or [])
    ic = P.iteration_configuration(start, it_cfg["duration_days"], it_cfg["count"], it_cfg["title_prefix"], existing)
    desc = (f"重置迭代字段 `{field['name']}`：{it_cfg['count']} 个 × {it_cfg['duration_days']} 天，从 {start} 开始，"
            f"标题 {it_cfg['title_prefix']}1..{it_cfg['count']}")
    try:
        res = api.mutate(desc, M_UPDATE_FIELD, {"input": {"fieldId": field["id"], "iterationConfiguration": ic}})
    except GhError as e:
        if not any("id" in x for x in ic["iterations"]):
            raise
        warn(f"带原迭代 id 更新失败（{e}），改为不带 id 重建迭代（已有 item 的 Bolt 值可能被清空）")
        for x in ic["iterations"]:
            x.pop("id", None)
        res = api.mutate(desc + "（不带 id）", M_UPDATE_FIELD,
                         {"input": {"fieldId": field["id"], "iterationConfiguration": ic}})
    if res is not None:
        field.update(res["updateProjectV2Field"]["projectV2Field"])
        done(f"迭代字段 `{field['name']}` 已重置为从 {start} 开始")


def ensure_views(api: Api, org: str, project: dict, cfg: dict, *, delete_default: bool = True) -> None:
    views = project["views"]["nodes"]
    have = {v["name"]: v for v in views}
    ids = {name: f.get("databaseId") for name, f in fields_by_name(project).items()}
    node_ids = {name: f.get("id") for name, f in fields_by_name(project).items()}
    created_any = False
    for v in cfg["views"]:
        if v["name"] in have:
            skip(f"视图「{v['name']}」已存在（API 不支持修改分组/列，需改请在 UI 调整或删除后重跑）")
            continue
        body, notes = P.view_rest_body(v, ids)
        for n in notes:
            warn(n)
        try:
            res = api.write(f"创建视图「{v['name']}」（{v['layout']}，REST）", "POST",
                            f"orgs/{org}/projectsV2/{project['number']}/views", body, projects_api=True,
                            fake={"name": v["name"]})
            if not api.dry_run:
                done(f"已创建视图「{v['name']}」")
            created_any = True
            views.append({"id": (res or {}).get("node_id", ""), "name": v["name"],
                          "number": (res or {}).get("number")})
        except GhError as e:
            warn(f"REST 创建视图「{v['name']}」失败（{e}），改用 GraphQL（不支持 group_by/看板列，需在 UI 补设）")
            _create_view_graphql(api, project, v, node_ids)
            created_any = True
    if delete_default:
        default = have.get("View 1")
        if default and (created_any or len(views) > 1):
            try:
                api.mutate("删除默认视图「View 1」", M_DELETE_VIEW, {"input": {"viewId": default["id"]}})
                if not api.dry_run:
                    done("已删除默认视图「View 1」")
            except GhError as e:
                warn(f"无法删除默认视图「View 1」（{e}），请在 UI 中手工删除")


def _create_view_graphql(api: Api, project: dict, v: dict, node_ids: dict[str, str]) -> None:
    layout = P.GRAPHQL_LAYOUT[v["layout"].lower()]
    inp: dict[str, Any] = {"projectId": project["id"], "name": v["name"], "layout": layout}
    if layout != "ROADMAP_LAYOUT":
        vis = [node_ids[n] for n in v.get("visible_fields", []) if n in node_ids]
        if vis:
            inp["configuration"] = {"visibleFieldIds": vis}
    res = api.mutate(f"创建视图「{v['name']}」（GraphQL）", M_CREATE_VIEW, {"input": inp})
    if res is not None and v.get("filter"):
        view_id = res["createProjectV2View"]["projectV2View"]["id"]
        api.mutate(f"设置视图「{v['name']}」过滤器", M_UPDATE_VIEW, {"input": {"viewId": view_id, "filter": v["filter"]}})
    if v.get("group_by") or v.get("vertical_group_by"):
        warn(f"视图「{v['name']}」需在 UI 设置：列={v.get('vertical_group_by') or '-'}，分组={v.get('group_by') or '-'}")


def mark_template(api: Api, project: dict) -> None:
    if project.get("template"):
        skip("Project 已标记为模板")
        return
    try:
        api.mutate("将 Project 标记为 org 模板", M_MARK_TEMPLATE, {"input": {"projectId": project["id"]}})
        if not api.dry_run:
            done("已标记为 org 模板")
    except GhError as e:
        warn(f"标记模板失败（{e}）。可在 Project Settings → Make template 手工操作")


def link_repository(api: Api, project: dict, repo_node_id: str, repo_full: str) -> None:
    linked = {r["nameWithOwner"].lower() for r in ((project.get("repositories") or {}).get("nodes") or [])}
    if repo_full.lower() in linked:
        skip(f"Project 已关联仓库 {repo_full}")
        return
    api.mutate(f"关联 Project 与仓库 {repo_full}", M_LINK_REPO,
               {"input": {"projectId": project["id"], "repositoryId": repo_node_id}})
    if not api.dry_run:
        done(f"已关联仓库 {repo_full}")


def set_team_collaborators(api: Api, project: dict, team_node_ids: dict[str, str], role: str = "WRITER") -> None:
    """把 AI-DLC teams 设为 Project 协作者（复制 Project 不会带上协作者）。"""
    collabs = [{"teamId": tid, "role": role} for tid in team_node_ids.values() if tid]
    if not collabs:
        warn("没有可用的 team node id，跳过 Project 协作者设置")
        return
    try:
        api.mutate(f"把 teams {', '.join(team_node_ids)} 设为 Project 协作者（{role}）", M_COLLABORATORS,
                   {"input": {"projectId": project["id"], "collaborators": collabs}})
        if not api.dry_run:
            done(f"已设置 {len(collabs)} 个 team 为 Project 协作者（{role}）")
    except GhError as e:
        warn(f"设置 Project 协作者失败（{e}），请在 Project Settings → Manage access 手工添加 teams")


def remove_builtin_workflows(api: Api, project: dict) -> None:
    """删除已启用的内置 workflows。

    AI-DLC 的 Status 流转全部由 Actions 负责；内置的 “Item closed → Done”“Pull request merged → Done” 等
    会在 Unit 因 `Closes #M` 关闭时把卡片直接改成完成，与 code-pr.yml / deploy.yml 冲突。
    GraphQL 只提供 deleteProjectV2Workflow（没有 disable / update），所以对“已启用”的直接删除；
    已关闭的保持不动（不影响状态）。复制模板 Project 时 workflows 会被一起复制，所以模板里删干净即可。
    """
    if (project.get("workflows") or {}).get("unreadable"):
        warn("无法读取内置 workflows，请在 Project → Workflows 中确认全部关闭")
        return
    wfs = (project.get("workflows") or {}).get("nodes") or []
    enabled = [w for w in wfs if w and w.get("enabled")]
    if not wfs and not project.get("_simulated"):
        skip("未读到任何内置 workflow（或已全部删除）")
        return
    if not enabled:
        skip(f"内置 workflows 均已关闭（共 {len(wfs)} 个）")
        return
    for w in enabled:
        try:
            api.mutate(f"删除已启用的内置 workflow「{w['name']}」（状态由 Actions 统一管理）", M_DELETE_WORKFLOW,
                       {"input": {"workflowId": w["id"]}})
            if not api.dry_run:
                done(f"已删除内置 workflow「{w['name']}」")
        except GhError as e:
            warn(f"无法删除内置 workflow「{w['name']}」（{e}），请在 Project → Workflows 中手工关闭")
