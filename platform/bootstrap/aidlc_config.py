"""加载与校验 config/aidlc.config.json（单一事实来源）。纯逻辑，无网络。"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

PLATFORM_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = PLATFORM_ROOT / "config" / "aidlc.config.json"
TEMPLATE_COPY_RELPATH = Path(".github") / "aidlc" / "aidlc.config.json"

DEFAULT_TEMPLATE_PROJECT_TITLE = "AI-DLC 项目模板"
DEFAULT_TEMPLATE_REPO = "aidlc-project-template"  # 模板仓库在 GitHub 上的仓库名（由 project-template/ 推送而来）
# 本 sample 仓库中模板仓库源码的本地目录（sync_config.py 的默认目标）
DEFAULT_TEMPLATE_DIR = PLATFORM_ROOT.parent / "project-template"

# Projects v2 限制（见 GitHub 文档 About Projects / Issue types 的限额说明）
MAX_FIELDS = 50
MAX_OPTIONS = 50
MAX_ISSUE_TYPES = 25
SINGLE_SELECT_COLORS = {"GRAY", "BLUE", "GREEN", "YELLOW", "ORANGE", "RED", "PINK", "PURPLE"}
ISSUE_TYPE_COLORS = {c.lower() for c in SINGLE_SELECT_COLORS}
CUSTOM_FIELD_TYPES = {"TEXT", "SINGLE_SELECT", "NUMBER", "DATE", "ITERATION"}  # MULTI_SELECT 暂不由脚本创建
LAYOUTS = {"TABLE", "BOARD", "ROADMAP"}

# 新建 Project 自带的内置字段（名称 -> GraphQL ProjectV2FieldType）。都计入 50 个字段上限。
BUILTIN_FIELDS: dict[str, str] = {
    "Title": "TITLE",
    "Assignees": "ASSIGNEES",
    "Status": "SINGLE_SELECT",
    "Labels": "LABELS",
    "Linked pull requests": "LINKED_PULL_REQUESTS",
    "Milestone": "MILESTONE",
    "Repository": "REPOSITORY",
    "Reviewers": "REVIEWERS",
    "Parent issue": "PARENT_ISSUE",
    "Sub-issues progress": "SUB_ISSUES_PROGRESS",
    "Type": "ISSUE_TYPE",
    "Tracks": "TRACKS",
    "Tracked by": "TRACKED_BY",
}
# REST views 文档：这些字段不能用于 group_by / vertical_group_by；实测 Labels 也不能分组
UNGROUPABLE = {"Title", "Reviewers", "Linked pull requests", "Sub-issues progress", "Tracked by", "Tracks", "Labels"}

_HEX6 = re.compile(r"^[0-9a-fA-F]{6}$")
_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*$")


class ConfigError(ValueError):
    pass


def load_config(path: str | Path | None = None, *, validate_now: bool = True) -> dict:
    p = Path(path) if path else DEFAULT_CONFIG_PATH
    try:
        cfg = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError as e:
        raise ConfigError(f"找不到配置文件：{p}") from e
    except json.JSONDecodeError as e:
        raise ConfigError(f"配置文件不是合法 JSON：{p}：{e}") from e
    if validate_now:
        errors, _ = validate(cfg)
        if errors:
            raise ConfigError("配置校验失败：\n  - " + "\n  - ".join(errors))
    return cfg


# --------------------------------------------------------------------------- 查询辅助

def status_by_key(cfg: dict, key: str) -> dict:
    for s in cfg["statuses"]:
        if s["key"] == key:
            return s
    raise KeyError(f"config.statuses 中没有 key={key}")


def field_by_key(cfg: dict, key: str) -> dict:
    for f in cfg["fields"]:
        if f["key"] == key:
            return f
    raise KeyError(f"config.fields 中没有 key={key}")


def option_values(field: dict) -> set[str]:
    """单选字段可被引用的值：有 value 的按 value，否则按 name。"""
    return {o.get("value", o["name"]) for o in field.get("options", [])}


def option_name_for_value(field: dict, value: str) -> str:
    for o in field.get("options", []):
        if o.get("value", o["name"]) == value:
            return o["name"]
    raise KeyError(f"字段 {field['name']} 没有 value={value} 的选项")


def template_project_title(cfg: dict) -> str:
    return (cfg.get("project_template") or {}).get("title", DEFAULT_TEMPLATE_PROJECT_TITLE)


def template_repo_name(cfg: dict) -> str:
    return (cfg.get("project_template") or {}).get("repo", DEFAULT_TEMPLATE_REPO)


def filter_qualifier(field_name: str) -> str:
    """Projects 过滤器里字段名的写法：小写、空格变 -（例：AI-DLC Phase -> ai-dlc-phase）。"""
    return re.sub(r"\s+", "-", field_name.strip().lower())


# --------------------------------------------------------------------------- 校验

def validate(cfg: dict) -> tuple[list[str], list[str]]:
    """返回 (errors, warnings)。errors 非空表示配置不可用。"""
    E: list[str] = []
    W: list[str] = []

    for k in ("issue_types", "labels", "teams", "statuses", "fields", "views", "gates", "stages"):
        if k not in cfg:
            E.append(f"缺少顶层键 `{k}`")
    if E:
        return E, W

    teams = cfg["teams"]
    team_keys = set(teams)
    fields = cfg["fields"]
    fields_by_key = {f.get("key"): f for f in fields}
    statuses = cfg["statuses"]
    status_keys = [s.get("key") for s in statuses]
    status_key_set = set(status_keys)
    stages = cfg["stages"]

    # ---- issue types
    its = cfg["issue_types"]
    if len(its) > MAX_ISSUE_TYPES:
        E.append(f"issue_types 超过 {MAX_ISSUE_TYPES} 个")
    _dupes([t.get("name", "").lower() for t in its], "issue_types.name", E)
    for t in its:
        if not t.get("name"):
            E.append("issue_types 中有条目缺少 name")
        if t.get("color") and t["color"] not in ISSUE_TYPE_COLORS:
            E.append(f"issue_types[{t.get('name')}].color={t['color']} 非法（可选：{sorted(ISSUE_TYPE_COLORS)}）")

    # ---- labels
    _dupes([l.get("name", "").lower() for l in cfg["labels"]], "labels.name", E)
    label_names = {l.get("name") for l in cfg["labels"]}
    for l in cfg["labels"]:
        if not _HEX6.match(str(l.get("color", ""))):
            E.append(f"labels[{l.get('name')}].color={l.get('color')} 不是 6 位十六进制（不带 #）")
        if len(l.get("description", "")) > 100:
            E.append(f"labels[{l.get('name')}].description 超过 100 字符")
    for required in ("aidlc:intent", "aidlc:unit", "aidlc:incident", "aidlc:artifact", "aidlc:code",
                     "aidlc:rejected", "ai-generated", "needs-answers"):
        if required not in label_names:
            E.append(f"labels 缺少契约要求的标签 `{required}`")

    # ---- teams
    _dupes([t.get("slug") for t in teams.values()], "teams.slug", E)
    for k, t in teams.items():
        if not _SLUG.match(str(t.get("slug", ""))):
            E.append(f"teams.{k}.slug={t.get('slug')} 不是合法 slug（小写字母/数字/-）")
        if not t.get("name"):
            E.append(f"teams.{k} 缺少 name")

    # ---- fields
    _dupes([f.get("key") for f in fields], "fields.key", E)
    _dupes([f.get("name", "").lower() for f in fields], "fields.name", E)
    builtin_lower = {n.lower() for n in BUILTIN_FIELDS}
    for f in fields:
        name, ftype = f.get("name", ""), f.get("type")
        if not name or not f.get("key"):
            E.append(f"fields 中有条目缺少 key/name：{f}")
        if name.lower() in builtin_lower:
            E.append(f"fields[{name}] 与内置字段重名")
        if ftype not in CUSTOM_FIELD_TYPES:
            E.append(f"fields[{name}].type={ftype} 不支持（可选：{sorted(CUSTOM_FIELD_TYPES)}）")
        if ftype == "SINGLE_SELECT":
            opts = f.get("options") or []
            if not opts:
                E.append(f"fields[{name}] 是单选但没有 options")
            if len(opts) > MAX_OPTIONS:
                E.append(f"fields[{name}] 选项数 {len(opts)} 超过 {MAX_OPTIONS}")
            _dupes([o.get("name") for o in opts], f"fields[{name}].options.name", E)
            _dupes([o.get("value", o.get("name")) for o in opts], f"fields[{name}].options.value", E)
            for o in opts:
                if o.get("color") not in SINGLE_SELECT_COLORS:
                    E.append(f"fields[{name}].options[{o.get('name')}].color={o.get('color')} 非法")
        elif f.get("options"):
            W.append(f"fields[{name}] 类型为 {ftype}，options 会被忽略")
        if ftype == "ITERATION":
            it = f.get("iteration") or {}
            d, c = it.get("duration_days"), it.get("count")
            if not (isinstance(d, int) and 1 <= d <= 365):
                E.append(f"fields[{name}].iteration.duration_days 必须是 1..365 的整数")
            if not (isinstance(c, int) and 1 <= c <= 100):
                E.append(f"fields[{name}].iteration.count 必须是 1..100 的整数")
    total = len(BUILTIN_FIELDS) + len(fields)
    if total > MAX_FIELDS:
        E.append(f"字段总数（内置 {len(BUILTIN_FIELDS)} + 自定义 {len(fields)} = {total}）超过 {MAX_FIELDS}")

    for k in ("phase", "waiting_on", "approver_role", "ai_agent", "gate_decision", "revision", "unit_id",
              "artifact", "bolt"):
        if k not in fields_by_key:
            E.append(f"fields 缺少契约要求的 key `{k}`")
    if "bolt" in fields_by_key and fields_by_key["bolt"].get("type") != "ITERATION":
        E.append("fields[bolt] 必须是 ITERATION")

    # ---- statuses
    if len(statuses) > MAX_OPTIONS:
        E.append(f"statuses 数量 {len(statuses)} 超过 {MAX_OPTIONS}")
    _dupes(status_keys, "statuses.key", E)
    _dupes([s.get("name") for s in statuses], "statuses.name", E)
    phases = option_values(fields_by_key.get("phase", {}))
    waits = option_values(fields_by_key.get("waiting_on", {}))
    approvers = option_values(fields_by_key.get("approver_role", {}))
    for s in statuses:
        sk = s.get("key")
        if s.get("color") not in SINGLE_SELECT_COLORS:
            E.append(f"statuses[{sk}].color={s.get('color')} 非法")
        if phases and s.get("phase") not in phases:
            E.append(f"statuses[{sk}].phase={s.get('phase')} 不在 AI-DLC Phase 选项中")
        if waits and s.get("waiting_on") not in waits:
            E.append(f"statuses[{sk}].waiting_on={s.get('waiting_on')} 不在 Waiting On 的 value 中")
        ap = s.get("approver")
        if ap is not None:
            if approvers and ap not in approvers:
                E.append(f"statuses[{sk}].approver={ap} 不在 Approver Role 的 value 中")
            for part in ap.split("+"):
                if part not in team_keys:
                    E.append(f"statuses[{sk}].approver 引用了不存在的 team `{part}`")
    for must in ("intake", "done", "operate", "test", "gate_code", "gate_release", "build_ai"):
        if must not in status_key_set:
            E.append(f"statuses 缺少契约要求的 key `{must}`")
    for v in approvers:
        if v != "none":
            for part in v.split("+"):
                if part not in team_keys:
                    E.append(f"Approver Role 选项 value={v} 引用了不存在的 team `{part}`")

    # ---- stages
    for sk, st in stages.items():
        for attr in ("ai_status", "gate_status"):
            if st.get(attr) not in status_key_set:
                E.append(f"stages.{sk}.{attr}={st.get(attr)} 不是已知 status key")

    # ---- gates
    for gk, g in cfg["gates"].items():
        if gk not in status_key_set:
            E.append(f"gates.{gk} 不是已知 status key")
        for t in g.get("required_teams", []):
            if t not in team_keys:
                E.append(f"gates.{gk}.required_teams 引用了不存在的 team `{t}`")
            elif f"gate:approved:{t}" not in label_names and len(g.get("required_teams", [])) > 0:
                E.append(f"gates.{gk} 需要标签 `gate:approved:{t}`，但 labels 中没有")
        if not g.get("required_teams"):
            E.append(f"gates.{gk}.required_teams 不能为空")
        for attr in ("on_approve", "on_changes", "on_reject"):
            if g.get(attr) is not None and g[attr] not in status_key_set:
                E.append(f"gates.{gk}.{attr}={g[attr]} 不是已知 status key")
        if g.get("on_approve") is None:
            E.append(f"gates.{gk} 缺少 on_approve")
        a = g.get("artifact_stage")
        if a is not None and a not in stages:
            E.append(f"gates.{gk}.artifact_stage={a} 不在 stages 中")
        if a is not None and stages.get(a, {}).get("gate_status") not in (None, gk):
            W.append(f"gates.{gk}.artifact_stage={a}，但 stages.{a}.gate_status={stages[a].get('gate_status')}")
        if g.get("allow_reject") and not g.get("on_reject"):
            E.append(f"gates.{gk}.allow_reject=true 但缺少 on_reject")
    n = cfg.get("accept_as_is_after_revisions")
    if n is not None and not (isinstance(n, int) and n >= 1):
        E.append("accept_as_is_after_revisions 必须是 >= 1 的整数")

    # ---- views
    _dupes([v.get("name") for v in cfg["views"]], "views.name", E)
    field_types = {f["name"]: f.get("type") for f in fields if f.get("name")}
    field_types.update(BUILTIN_FIELDS)
    for v in cfg["views"]:
        vn, layout = v.get("name"), v.get("layout")
        if layout not in LAYOUTS:
            E.append(f"views[{vn}].layout={layout} 非法（TABLE/BOARD/ROADMAP）")
        for fname in v.get("visible_fields", []):
            if fname not in field_types:
                E.append(f"views[{vn}].visible_fields 引用了未知字段 `{fname}`")
        for attr in ("group_by", "vertical_group_by"):
            fname = v.get(attr)
            if not fname:
                continue
            if fname not in field_types:
                E.append(f"views[{vn}].{attr} 引用了未知字段 `{fname}`")
            elif fname in UNGROUPABLE:
                E.append(f"views[{vn}].{attr}=`{fname}` 不能用于分组")
        vg = v.get("vertical_group_by")
        if vg and field_types.get(vg) not in ("SINGLE_SELECT", "ITERATION"):
            E.append(f"views[{vn}].vertical_group_by 必须是单选或迭代字段（当前 `{vg}`）")
        if vg and layout != "BOARD":
            W.append(f"views[{vn}] 不是 BOARD，vertical_group_by 会被忽略")
        if layout == "BOARD" and not vg:
            W.append(f"views[{vn}] 是 BOARD 但没有 vertical_group_by，默认按 Status 分列")
        if layout == "ROADMAP" and v.get("visible_fields"):
            W.append(f"views[{vn}] 是 ROADMAP，REST API 不支持 visible_fields（将忽略）")
        W.extend(_check_filter(vn, v.get("filter", ""), cfg))

    return E, W


_BUILTIN_QUALIFIERS = {"label", "is", "status", "assignee", "type", "repo", "milestone", "reason", "no", "has",
                       "parent-issue", "sub-issues-progress", "author", "title", "created", "updated", "closed",
                       "last-updated", "iteration", "reviewers", "linked-pull-requests"}


def _check_filter(view_name: str, flt: str, cfg: dict) -> list[str]:
    """宽松检查视图过滤器里引用的字段/选项，只产生 warning。"""
    out: list[str] = []
    fq = {filter_qualifier(f["name"]): f for f in cfg["fields"]}
    for m in re.finditer(r'(-?)([\w-]+):("([^"]*)"|\S+)', flt or ""):
        qual = m.group(2).lower()
        val = m.group(4) if m.group(4) is not None else m.group(3)
        if qual in fq:
            f = fq[qual]
            if f.get("type") == "SINGLE_SELECT":
                names = {o["name"] for o in f["options"]}
                for part in val.split(","):
                    if part not in names:
                        out.append(f"views[{view_name}].filter 中 `{qual}:{part}` 不是字段选项名")
        elif qual not in _BUILTIN_QUALIFIERS:
            out.append(f"views[{view_name}].filter 中的 `{qual}:` 不是已知字段")
    return out


def _dupes(values: list, what: str, errors: list[str]) -> None:
    seen = set()
    for v in values:
        if v in seen:
            errors.append(f"{what} 重复：{v}")
        seen.add(v)


def render_issues(errors: list[str], warnings: list[str]) -> str:
    lines = []
    for e in errors:
        lines.append(f"  [错误] {e}")
    for w in warnings:
        lines.append(f"  [提示] {w}")
    return "\n".join(lines)


def any_to_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"
