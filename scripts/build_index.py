# -*- coding: utf-8 -*-
"""从运行手册生成速查索引（Markdown / CSV / JSON 三份，同源生成）。

用法：
    python scripts/build_index.py
    python scripts/build_index.py --check   # 只校验生成结果是否与手册一致，不写文件

索引只由 docs/troubleshooting-runbook.md 生成，任何手改索引文件都会被 --check 判为不一致。
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import runbook_lib as lib

ROOT = Path(__file__).resolve().parent.parent
RUNBOOK = ROOT / "docs" / "troubleshooting-runbook.md"
MD_OUT = ROOT / "docs" / "index-by-alert.md"
CSV_OUT = ROOT / "docs" / "index-by-alert.csv"
JSON_OUT = ROOT / "data" / "index.json"


def rows(entries):
    """把条目展开成索引行：每个告警名（主名与别名）一行。"""
    out = []
    for e in entries:
        for name in e.all_alerts:
            out.append(
                {
                    "alert": name,
                    "role": "主告警名" if name == e.alert else "别名",
                    "entry_id": e.fid,
                    "title": e.title,
                    "level": e.level,
                    "line": e.start_line,
                }
            )
    out.sort(key=lambda r: (r["entry_id"], r["role"] != "主告警名", r["alert"]))
    return out


def render_markdown(data, entries):
    mains = sum(1 for r in data if r["role"] == "主告警名")
    lines = [
        "# 速查索引：按告警名称查故障条目",
        "",
        "> 本文件由 `scripts/build_index.py` 从 `docs/troubleshooting-runbook.md` 生成，请勿手工编辑；",
        "> 条目变更后重新生成即可。检索大小写不敏感，主告警名与别名都能命中同一条目。",
        "",
        "- 条目总数：" + str(len(entries)),
        "- 告警名总数：" + str(len(data)) + "（主告警名 " + str(mains) + " 个，别名 " + str(len(data) - mains) + " 个）",
        "- 机读版本：`docs/index-by-alert.csv`、`data/index.json`",
        "",
        "## 索引表",
        "",
        "| 告警名称 | 类型 | 条目 | 故障名称 | 级别 | 条目起始行 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for r in data:
        lines.append(
            "| `" + r["alert"] + "` | " + r["role"] + " | " + r["entry_id"] + " | " + r["title"] + " | " + r["level"] + " | " + str(r["line"]) + " |"
        )
    lines += ["", "## 按级别分组的条目", ""]
    for level in ("P1", "P2", "P3"):
        ids = [e.fid for e in entries if e.level == level]
        if ids:
            lines.append("- " + level + "：" + "、".join(ids))
    lines += [
        "",
        "## 检索示例",
        "",
        "```bash",
        "# 在索引里按告警名检索（大小写不敏感）",
        "grep -i REDIS_MEMORY_HIGH docs/index-by-alert.md",
        "# 在 CSV 里按同一关键字检索",
        "grep -i REDIS_MEMORY_HIGH docs/index-by-alert.csv",
        "# 用脚本检索（返回条目编号与起始行）",
        "python scripts/lookup_alert.py REDIS_MEMORY_HIGH",
        "```",
        "",
    ]
    return "\n".join(lines)


def render_csv(data):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["alert", "role", "entry_id", "title", "level", "line"])
    for r in data:
        w.writerow([r["alert"], r["role"], r["entry_id"], r["title"], r["level"], r["line"]])
    return buf.getvalue()


def render_json(data, entries):
    payload = {
        "source": "docs/troubleshooting-runbook.md",
        "generator": "scripts/build_index.py",
        "entry_count": len(entries),
        "alert_count": len(data),
        "entries": [
            {
                "entry_id": e.fid,
                "title": e.title,
                "level": e.level,
                "primary_alert": e.alert,
                "aliases": list(e.aliases),
                "line": e.start_line,
            }
            for e in entries
        ],
        "alerts": data,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="生成按告警名称检索的速查索引")
    ap.add_argument("--check", action="store_true", help="只比较生成结果与现有文件，不写盘")
    args = ap.parse_args(argv)

    entries = lib.parse_runbook(RUNBOOK)
    data = rows(entries)
    rendered = {
        MD_OUT: render_markdown(data, entries),
        CSV_OUT: render_csv(data),
        JSON_OUT: render_json(data, entries),
    }

    if args.check:
        stale = []
        for path, content in rendered.items():
            if not path.exists() or path.read_text(encoding="utf-8") != content:
                stale.append(path.relative_to(ROOT).as_posix())
        if stale:
            print("索引与手册不一致：" + ", ".join(stale))
            return 1
        print("索引一致：" + str(len(entries)) + " 个条目 / " + str(len(data)) + " 个告警名")
        return 0

    for path, content in rendered.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        print("已生成 " + path.relative_to(ROOT).as_posix() + "（" + str(len(content)) + " 字符）")
    print("合计 " + str(len(entries)) + " 个条目 / " + str(len(data)) + " 个告警名")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
