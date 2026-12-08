#!/usr/bin/env python3
"""校验 config/aidlc.config.json，并复制到模板仓库的 .github/aidlc/aidlc.config.json。

用法：
  python3 bootstrap/sync_config.py                       # 校验 + 复制到 ../project-template（本 sample 仓库中的模板源码）
  python3 bootstrap/sync_config.py --target /path/to/repo # 指定任意仓库工作目录（如已存在的项目仓库）
  python3 bootstrap/sync_config.py --check                # 只检查副本是否一致（CI 用，不一致返回 1）
  python3 bootstrap/sync_config.py --validate-only

只写本地文件，不访问 GitHub。复制后请在目标仓库提交并推送（或开 PR）。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import aidlc_config as C  # noqa: E402


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="AI-DLC：校验并同步配置到模板仓库")
    p.add_argument("--config", help="配置文件（默认 config/aidlc.config.json）")
    p.add_argument("--target", help="目标仓库根目录（默认 ../project-template）")
    p.add_argument("--check", action="store_true", help="只检查目标副本是否与平台配置一致")
    p.add_argument("--validate-only", action="store_true")
    p.add_argument("--dry-run", action="store_true", help="只打印将要写入的文件")
    args = p.parse_args(argv)

    src = Path(args.config) if args.config else C.DEFAULT_CONFIG_PATH
    try:
        cfg = C.load_config(src, validate_now=False)
    except C.ConfigError as e:
        print(f"[错误] {e}")
        return 2
    errors, warnings = C.validate(cfg)
    print(f"校验 {src}：{len(errors)} 个错误，{len(warnings)} 个提示")
    if errors or warnings:
        print(C.render_issues(errors, warnings))
    if errors:
        print("[错误] 配置无效，未同步")
        return 1
    print(f"[完成] 配置有效：{len(cfg['statuses'])} 列、{len(cfg['fields'])} 个自定义字段、"
          f"{len(cfg['views'])} 个视图、{len(cfg['gates'])} 个 Gate")
    if args.validate_only:
        return 0

    target_root = Path(args.target) if args.target else C.DEFAULT_TEMPLATE_DIR
    dest = target_root / C.TEMPLATE_COPY_RELPATH
    data = src.read_bytes()

    if args.check:
        if dest.is_file() and dest.read_bytes() == data:
            print(f"[完成] {dest} 与平台配置一致")
            return 0
        print(f"[错误] {dest} 与平台配置不一致（或不存在），请运行 sync_config.py 同步")
        return 1

    if not target_root.is_dir():
        print(f"[错误] 目标目录不存在：{target_root}")
        return 2
    if dest.is_file() and dest.read_bytes() == data:
        print(f"[跳过] {dest} 已是最新")
        return 0
    if args.dry_run:
        print(f"[计划] 写入 {dest}（{len(data)} 字节）")
        return 0
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    print(f"[完成] 已写入 {dest}")
    print("下一步：在目标仓库 git add/commit/push（已存在的项目仓库建议开 PR）。"
          "注意：config 中字段/选项改名后，还需对已有 Project 重跑 new_project.py 或 setup_org.py 以对齐看板。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
