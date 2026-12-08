#!/usr/bin/env python3
"""导出线上 Project 的字段/选项/视图/内置 workflows 为 JSON，并可与 config 比对。

用途：管理员在 UI 里调整了看板（加选项、改颜色、改视图），用它把改动“抓回” config。
用法：
  python3 bootstrap/export_project.py --org <your-org> --number 3 [--out project-3.json] [--compare]
只读，需 scope read:project（或 project）。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import aidlc_config as C  # noqa: E402
import payloads as P  # noqa: E402
import project_ops as PO  # noqa: E402
from gh import Api, GhError, fail  # noqa: E402


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="AI-DLC：导出 Project 配置")
    p.add_argument("--org", required=True)
    p.add_argument("--number", required=True, type=int)
    p.add_argument("--out", help="输出文件（默认打印到终端）")
    p.add_argument("--compare", action="store_true", help="与 config/aidlc.config.json 比对并列出差异")
    p.add_argument("--config", help="比对用的配置文件")
    p.add_argument("--from-file", help="（调试）用保存的 GraphQL 结果 JSON 代替在线查询")
    args = p.parse_args(argv)

    if args.from_file:
        project = json.loads(Path(args.from_file).read_text(encoding="utf-8"))
    else:
        api = Api("live")  # 只读
        try:
            project = PO.load_project(api, args.org, args.number)
        except GhError as e:
            if e.is_scope_error:
                fail(f"读取失败（{e}）。请运行 gh auth refresh -h github.com -s read:project")
            raise
        if project is None:
            fail(f"找不到 Project {args.org}#{args.number}")

    exp = P.export_project(project)
    text = json.dumps(exp, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"[完成] 已导出到 {args.out}")
    else:
        print(text)

    if args.compare:
        cfg = C.load_config(args.config)
        diffs = P.compare_export_to_config(exp, cfg)
        print("---- 与 config 的差异 ----")
        if not diffs:
            print("  无差异")
        for d in diffs:
            print(f"  - {d}")
        print("提示：把需要保留的改动手工合入 config/aidlc.config.json，再运行 sync_config.py。"
              "slice by / field sum / column limit 无法通过 API 读取，不在导出中。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
