"""`gh` CLI 的薄封装（只用 Python 标准库）。

所有 bootstrap 脚本都通过这里访问 GitHub：
- REST：`gh api -X METHOD path --input -`
- GraphQL：`gh api graphql --input -`（变量以 JSON 传入，支持列表/对象）

三种运行模式：
- live      真实执行读写
- dry-run   执行只读查询，写操作只打印“[计划]”；读失败（缺 scope 等）时按“资源不存在”继续
- offline   完全不联网（读返回“不存在”，写只打印），用于测试/演示脚本流程
"""

from __future__ import annotations

import json
import re
import shutil
# 通过参数列表调用 gh / git / openssl / kiro-cli 等本机 CLI（不使用 shell=True）
import subprocess  # nosec B404
import sys
import time
from typing import Any

PROJECTS_API_VERSION = "2026-03-10"  # REST Projects v2（fields/views/items）所需的 API 版本

_MISSING = object()
_TRANSIENT = re.compile(
    r"HTTP (500|502|503|504)|secondary rate limit|submitted too quickly|abuse detection|"
    r"timed? ?out|connection reset|unexpected EOF|i/o timeout|something went wrong",
    re.IGNORECASE,
)

WARNINGS: list[str] = []
_PLANS: list[str] = []


# --------------------------------------------------------------------------- 输出

def info(msg: str) -> None:
    print(f"[信息] {msg}", flush=True)


def done(msg: str) -> None:
    print(f"[完成] {msg}", flush=True)


def skip(msg: str) -> None:
    print(f"[跳过] {msg}", flush=True)


def warn(msg: str) -> None:
    WARNINGS.append(msg)
    print(f"[警告] {msg}", flush=True)


def step(msg: str) -> None:
    print(f"\n==> {msg}", flush=True)


def plan(msg: str) -> None:
    _PLANS.append(msg)
    print(f"[计划] {msg}", flush=True)


def fail(msg: str, code: int = 1) -> None:
    print(f"[错误] {msg}", file=sys.stderr, flush=True)
    sys.exit(code)


def print_warning_summary() -> None:
    if WARNINGS:
        print("\n---- 警告汇总（请逐条确认） ----")
        for i, w in enumerate(WARNINGS, 1):
            print(f"  {i}. {w}")


# --------------------------------------------------------------------------- 错误

class GhError(RuntimeError):
    def __init__(self, message: str, status: int | None = None, body: Any = None, cmd: str = ""):
        super().__init__(message)
        self.status = status
        self.body = body
        self.cmd = cmd

    @property
    def graphql_types(self) -> set[str]:
        if isinstance(self.body, dict):
            return {e.get("type", "") for e in self.body.get("errors", []) if isinstance(e, dict)}
        return set()

    @property
    def is_not_found(self) -> bool:
        return self.status == 404 or "NOT_FOUND" in self.graphql_types

    @property
    def is_scope_error(self) -> bool:
        text = str(self).lower()
        return (
            self.status in (401, 403)
            or "INSUFFICIENT_SCOPES" in self.graphql_types
            or "FORBIDDEN" in self.graphql_types
            or "scope" in text
            or "resource not accessible" in text
        )


def _parse_status(stderr: str, body: Any) -> int | None:
    m = re.search(r"HTTP (\d{3})", stderr or "")
    if m:
        return int(m.group(1))
    if isinstance(body, dict) and str(body.get("status", "")).isdigit():
        return int(body["status"])
    return None


def _loads(text: str) -> Any:
    text = (text or "").strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


GH_TIMEOUT_S = 600  # 单次 gh 调用的超时（--paginate 大列表也足够）
GH_CHECK_TIMEOUT_S = 60  # 预检（gh --version / gh auth status）的超时


def gh_path() -> str:
    """返回 gh 可执行文件的绝对路径（不经过 shell；找不到时退出）。"""
    path = shutil.which("gh")
    if path is None:
        fail("未找到 gh CLI，请先安装：https://cli.github.com/")
    return path


def run_gh(args: list[str], input_text: str | None = None, retries: int = 3) -> str:
    """执行 gh 命令，返回 stdout；临时性错误自动重试（指数退避）。

    参数以列表形式传给 subprocess（不使用 shell），请求体经 stdin 传入。
    """
    gh = gh_path()
    cmd_str = "gh " + " ".join(args)
    last: GhError | None = None
    for attempt in range(retries + 1):
        try:
            # 安全说明：参数为列表、不经过 shell；可执行文件是 shutil.which 解析出的 gh 绝对路径；
            # 参数由本仓库脚本根据管理员的命令行参数和配置文件拼出，不来自外部输入。
            p = subprocess.run([gh, *args], input=input_text, capture_output=True, text=True,  # nosec B603  # nosemgrep
                               timeout=GH_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            last = GhError(f"gh timed out after {GH_TIMEOUT_S}s", cmd=cmd_str)
            if attempt < retries:
                continue
            raise last
        if p.returncode == 0:
            return p.stdout
        body = _loads(p.stdout)
        status = _parse_status(p.stderr, body)
        msg = (p.stderr or "").strip() or (p.stdout or "").strip() or f"exit {p.returncode}"
        if isinstance(body, dict) and body.get("errors") and not msg:
            msg = "; ".join(e.get("message", "") for e in body["errors"])
        last = GhError(msg, status=status, body=body, cmd=cmd_str)
        if attempt < retries and _TRANSIENT.search(msg):
            wait = 2 ** attempt * 2
            print(f"[重试] {cmd_str[:80]} ... 临时错误，{wait}s 后第 {attempt + 1} 次重试", flush=True)
            time.sleep(wait)
            continue
        raise last
    raise last  # pragma: no cover


# --------------------------------------------------------------------------- API

class Api:
    """GitHub 访问入口。mode = live | dry-run | offline"""

    def __init__(self, mode: str = "live"):
        if mode not in ("live", "dry-run", "offline"):
            raise ValueError(f"unknown mode: {mode}")
        self.mode = mode
        self._scope_warned = False
        self._fake_seq = 0

    # ---- 模式
    @property
    def dry_run(self) -> bool:
        return self.mode != "live"

    @property
    def offline(self) -> bool:
        return self.mode == "offline"

    def fake_id(self, prefix: str) -> str:
        self._fake_seq += 1
        return f"DRYRUN_{prefix}_{self._fake_seq}"

    # ---- 底层
    @staticmethod
    def _rest_args(method: str, path: str, projects_api: bool, paginate: bool, has_body: bool) -> list[str]:
        args = ["api", "-X", method, path.lstrip("/"), "-H", "Accept: application/vnd.github+json"]
        if projects_api:
            args += ["-H", f"X-GitHub-Api-Version: {PROJECTS_API_VERSION}"]
        if paginate:
            args += ["--paginate", "--slurp"]
        if has_body:
            args += ["--input", "-"]
        return args

    def rest_raw(self, method: str, path: str, body: Any = None, *, projects_api: bool = False,
                 paginate: bool = False) -> Any:
        args = self._rest_args(method, path, projects_api, paginate, body is not None)
        out = run_gh(args, json.dumps(body, ensure_ascii=False) if body is not None else None)
        data = _loads(out)
        if paginate and isinstance(data, list) and data and all(isinstance(p, list) for p in data):
            data = [x for page in data for x in page]
        return data

    def graphql_raw(self, query: str, variables: dict | None = None, retries: int = 3) -> dict:
        payload = json.dumps({"query": query, "variables": variables or {}}, ensure_ascii=False)
        data = _loads(run_gh(["api", "graphql", "--input", "-"], payload, retries=retries))
        if isinstance(data, dict) and data.get("errors"):
            raise GhError("; ".join(e.get("message", "") for e in data["errors"]), body=data)
        return data.get("data", {}) if isinstance(data, dict) else {}

    def _on_read_error(self, e: GhError, default: Any, what: str) -> Any:
        if e.is_not_found and default is not _MISSING:
            return default
        if self.dry_run and e.is_scope_error:
            if not self._scope_warned:
                warn(f"dry-run 读取失败（令牌权限不足？）：{what}：{e}。后续将按“资源不存在”继续演练。"
                     "真正执行前请运行：gh auth refresh -s project,admin:org")
                self._scope_warned = True
            return None if default is _MISSING else default
        raise e

    # ---- 读
    def get(self, path: str, default: Any = _MISSING, *, projects_api: bool = False,
            paginate: bool = False) -> Any:
        """REST GET。404 时返回 default（若提供）。offline 模式直接返回 default/None。"""
        if self.offline:
            return None if default is _MISSING else default
        try:
            return self.rest_raw("GET", path, projects_api=projects_api, paginate=paginate)
        except GhError as e:
            return self._on_read_error(e, default, f"GET {path}")

    def query(self, query: str, variables: dict | None = None, default: Any = _MISSING) -> Any:
        """GraphQL 只读查询。"""
        if self.offline:
            return None if default is _MISSING else default
        try:
            return self.graphql_raw(query, variables)
        except GhError as e:
            return self._on_read_error(e, default, "GraphQL query")

    # ---- 写
    def write(self, desc: str, method: str, path: str, body: Any = None, *, fake: Any = None,
              projects_api: bool = False) -> Any:
        if self.dry_run:
            detail = f"  {method} {path}"
            if body is not None:
                detail += "  " + json.dumps(body, ensure_ascii=False)[:600]
            plan(desc + "\n" + detail)
            return fake
        return self.rest_raw(method, path, body, projects_api=projects_api)

    def mutate(self, desc: str, query: str, variables: dict, *, fake: Any = None) -> Any:
        if self.dry_run:
            plan(desc + "\n  GraphQL " + json.dumps(variables, ensure_ascii=False)[:600])
            return fake
        # 写操作不自动重试：超时/5xx 时请求可能已在服务端生效，盲目重试会产生重复资源
        # （例如 copyProjectV2 复制出两个同名 Project）。调用方自行"先查再重试"，脚本整体可重跑（幂等）。
        return self.graphql_raw(query, variables, retries=0)

    def cli(self, desc: str, args: list[str], *, input_text: str | None = None, redact: bool = False) -> str:
        if self.dry_run:
            shown = "gh " + " ".join(args)
            plan(desc + "\n  " + shown + ("  < (stdin 已隐藏)" if (input_text and redact) else ""))
            return ""
        return run_gh(args, input_text)

    # ---- 预检
    def check_prereqs(self, need_scopes: tuple[str, ...] = ("project",)) -> None:
        if self.offline:
            info("offline 模式：跳过 gh 版本 / 认证检查")
            return
        gh = gh_path()
        # 安全说明同 run_gh：列表参数、不经过 shell、gh 为绝对路径，参数为固定字面量。
        ver = subprocess.run([gh, "--version"], capture_output=True, text=True,  # nosec B603  # nosemgrep
                             timeout=GH_CHECK_TIMEOUT_S).stdout
        m = re.search(r"gh version (\d+)\.(\d+)", ver)
        if m and (int(m.group(1)), int(m.group(2))) < (2, 48):
            warn(f"gh 版本过旧（{m.group(0)}），需要 >= 2.48（--slurp），建议 >= 2.106")
        st = subprocess.run([gh, "auth", "status"], capture_output=True, text=True,  # nosec B603  # nosemgrep
                            timeout=GH_CHECK_TIMEOUT_S)
        text = st.stdout + st.stderr
        if st.returncode != 0 and "Logged in" not in text:
            fail("gh 未登录：请先运行 gh auth login")
        # 仅检查 active 账号那一段
        active = text
        blocks = re.split(r"\n\s*(?=✓|X )", text)
        for b in blocks:
            if "Active account: true" in b:
                active = b
        m = re.search(r"Token scopes: (.*)", active)
        if m:
            scopes = {s.strip(" '\"") for s in m.group(1).split(",")}
            missing = [s for s in need_scopes if s not in scopes]
            if missing:
                msg = (f"当前 gh 令牌缺少 scope：{', '.join(missing)}。请运行："
                       f"gh auth refresh -h github.com -s {','.join(missing)}")
                if self.dry_run:
                    warn(msg)
                else:
                    fail(msg)
        # GH_TOKEN / App 令牌时无法从 auth status 看到 scope，不做强制


def add_mode_args(parser) -> None:
    parser.add_argument("--dry-run", action="store_true", help="只打印计划执行的写操作（只读查询照常执行）")
    parser.add_argument("--offline", action="store_true", help="完全不联网的演练（隐含 --dry-run）")


def api_from_args(args) -> Api:
    mode = "offline" if getattr(args, "offline", False) else ("dry-run" if getattr(args, "dry_run", False) else "live")
    if mode != "live":
        print(f"*** {mode} 模式：不会对 GitHub 做任何写操作 ***")
    return Api(mode)
