# -*- coding: utf-8 -*-
"""按告警名称检索故障条目。

用法：
    python scripts/lookup_alert.py REDIS_MEMORY_HIGH
    python scripts/lookup_alert.py redis_memory_high queue_backlog_high
    python scripts/lookup_alert.py --list            # 列出全部告警名
退出码：全部命中 0，有任一未命中 1。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import runbook_lib as lib

ROOT = Path(__file__).resolve().parent.parent
RUNBOOK = ROOT / "docs" / "troubleshooting-runbook.md"


def build_map(entries):
    """告警名（大写）到 (条目, 是否主名) 的映射。"""
    table = {}
    for e in entries:
        for name in e.all_alerts:
            table[name.upper()] = (e, name == e.alert)
    return table


def main(argv=None):
    ap = argparse.ArgumentParser(description="按告警名称检索故障条目")
    ap.add_argument("alerts", nargs="*", help="一个或多个告警名称（大小写不敏感）")
    ap.add_argument("--list", action="store_true", help="列出全部告警名")
    ap.add_argument("--runbook", default=str(RUNBOOK))
    args = ap.parse_args(argv)

    entries = lib.parse_runbook(args.runbook)
    table = build_map(entries)

    if args.list or not args.alerts:
        for name in sorted(table):
            e, primary = table[name]
            print(("主 " if primary else "别 ") + name + " -> " + e.fid + " " + e.title)
        return 0

    missing = 0
    for query in args.alerts:
        hit = table.get(query.strip().upper())
        if hit is None:
            print("未命中 " + query)
            missing += 1
            continue
        e, primary = hit
        sys.stdout.write(
            "命中 " + query + " -> " + e.fid + " | " + e.title + " | " + e.level + " | "
            + ("主告警名" if primary else "别名") + " | 手册第 " + str(e.start_line) + " 行\n"
        )
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
