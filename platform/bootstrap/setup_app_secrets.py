#!/usr/bin/env python3
"""设置 org 级 GitHub App 凭据：变量 AIDLC_APP_ID、密钥 AIDLC_APP_PRIVATE_KEY（visibility = all）。

用法：
  python3 bootstrap/setup_app_secrets.py --org <your-org> --app-id <APP_ID> --key-file <path/to/app-private-key.pem> --dry-run

密钥加密由 `gh secret set` 完成（libsodium sealed box，标准库无法实现），私钥内容通过 stdin 传入，不出现在命令行。
需要 scope：admin:org。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gh import (GhError, add_mode_args, api_from_args, done, fail, info,  # noqa: E402
                print_warning_summary, skip, step, warn)

VAR_NAME = "AIDLC_APP_ID"
# 下面是 org 级 Actions 密钥的“名称”，不是密钥值
SECRET_NAME = "AIDLC_APP_PRIVATE_KEY"  # nosec B105


def validate_key(text: str) -> str | None:
    t = text.strip()
    if not t.startswith("-----BEGIN") or "PRIVATE KEY-----" not in t or "-----END" not in t:
        return "不是 PEM 格式的私钥（GitHub App 私钥文件应以 -----BEGIN 开头、包含 PRIVATE KEY 标记）"
    return None


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="AI-DLC：设置 org 级 GitHub App 变量与密钥")
    p.add_argument("--org", required=True)
    p.add_argument("--app-id", required=True, type=int)
    p.add_argument("--key-file", required=True, help="GitHub App 私钥 .pem 文件")
    add_mode_args(p)
    args = p.parse_args(argv)
    api = api_from_args(args)

    key_path = Path(args.key_file).expanduser()
    if not key_path.is_file():
        fail(f"找不到私钥文件：{key_path}")
    key = key_path.read_text(encoding="utf-8")
    err = validate_key(key)
    if err:
        fail(f"{key_path}：{err}")

    step("预检")
    api.check_prereqs(("admin:org",))

    step(f"org 变量 {VAR_NAME}")
    cur = api.get(f"orgs/{args.org}/actions/variables/{VAR_NAME}", default=None)
    if cur and str(cur.get("value")) == str(args.app_id) and cur.get("visibility") == "all":
        skip(f"{VAR_NAME}={args.app_id}（visibility=all）已设置")
    else:
        api.cli(f"设置 org 变量 {VAR_NAME}={args.app_id}（visibility=all）",
                ["variable", "set", VAR_NAME, "--org", args.org, "--visibility", "all", "--body", str(args.app_id)])
        if not api.dry_run:
            done(f"已设置 {VAR_NAME}")

    step(f"org 密钥 {SECRET_NAME}")
    exists = api.get(f"orgs/{args.org}/actions/secrets/{SECRET_NAME}", default=None)
    if exists:
        info(f"{SECRET_NAME} 已存在（更新于 {exists.get('updated_at')}），将覆盖为新私钥")
    api.cli(f"设置 org 密钥 {SECRET_NAME}（visibility=all，内容来自 {key_path.name}）",
            ["secret", "set", SECRET_NAME, "--org", args.org, "--visibility", "all"],
            input_text=key, redact=True)
    if not api.dry_run:
        done(f"已设置 {SECRET_NAME}")

    step("检查 App 是否已安装到 org")
    if api.offline:
        info("offline：跳过")
    else:
        try:
            inst = api.rest_raw("GET", f"orgs/{args.org}/installations")
            mine = next((i for i in inst.get("installations", []) if i.get("app_id") == args.app_id), None)
            if not mine:
                warn(f"App {args.app_id} 尚未安装到 {args.org}：在 App 设置页 → Install App → 选择 {args.org} → All repositories")
            elif mine.get("repository_selection") != "all":
                warn("App 只安装到了选定仓库；新建项目仓库后需要手工把仓库加入安装范围（建议改为 All repositories）")
            else:
                done("App 已安装到 All repositories")
        except GhError as e:
            warn(f"无法检查 App 安装情况（{e}）")

    print("\n提示：Actions 中用 actions/create-github-app-token（模板仓库 workflows 已按 commit SHA 固定版本），"
          "app-id: ${{ vars.AIDLC_APP_ID }}，private-key: ${{ secrets.AIDLC_APP_PRIVATE_KEY }}，"
          "owner: ${{ github.repository_owner }}")
    print("如已有项目仓库在设置 App 之前创建，请重跑 new_project.py，以便把 App 加入 ruleset bypass。")
    print_warning_summary()
    return 0


if __name__ == "__main__":
    sys.exit(main())
