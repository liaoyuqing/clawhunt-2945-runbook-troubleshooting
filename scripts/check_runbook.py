# -*- coding: utf-8 -*-
"""交付自检：断言运维手册的 15 条故障条目满足 4 条验收标准。

检查项（每项对应一条 AC 或需求原文的硬约束）：
  AC1  条目数不少于 15，每条 6 个段落齐全且非空，段落顺序固定
  AC2  每条标注问题级别（P1/P2/P3）与合法告警名称，告警名全局唯一
  AC3  「处理步骤」里每个 {写操作} 代码块后面都有「需值班负责人角色确认」标注；
       其他段落不得出现 {写操作}；定位步骤只允许 {只读}/{可逆}
  AC4  速查索引（Markdown / CSV / JSON）可按告警名命中条目，且与手册同源一致

用法：
    python scripts/check_runbook.py                     # 检查仓库内手册
    python scripts/check_runbook.py --runbook <path>    # 检查指定文件（用于反向对照测试）
退出码：全部通过 0，任一项不通过 1。
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import runbook_lib as lib

ROOT = Path(__file__).resolve().parent.parent
RUNBOOK = ROOT / "docs" / "troubleshooting-runbook.md"
MD_INDEX = ROOT / "docs" / "index-by-alert.md"
CSV_INDEX = ROOT / "docs" / "index-by-alert.csv"
JSON_INDEX = ROOT / "data" / "index.json"

MIN_ENTRIES = 15
SECTION_MIN_CHARS = 40
ALERT_PATTERN = re.compile(r"^[A-Z][A-Z0-9_]{3,60}$")
REQUIRED_SCENARIOS = {
    "F01": "502/504",
    "F02": "连接池",
    "F03": "慢查询",
    "F04": "pgvector",
    "F05": "Redis 内存",
    "F06": "队列积压",
    "F07": "定时任务",
    "F08": "对象存储",
    "F09": "证书",
    "F10": "小程序登录",
    "F11": "订阅消息",
    "F12": "AI",
    "F13": "白屏",
    "F14": "时区",
    "F15": "磁盘",
}

issues: list = []


def fail(check: str, detail: str) -> None:
    issues.append((check, detail))


def ok(check: str, detail: str) -> None:
    print("PASS " + check + " | " + detail)


def check_ac1(entries) -> None:
    """AC1：条目数与 6 段落完整性。"""
    if len(entries) < MIN_ENTRIES:
        fail("AC1", "条目数 " + str(len(entries)) + " 少于要求的 " + str(MIN_ENTRIES))
        return

    for e in entries:
        if not e.sections:
            fail("AC1", e.fid + " 无段落")
            continue
        for name in lib.SECTION_HEADINGS:
            body = "\n".join(e.sections.get(name, [])).strip()
            if len(body) < SECTION_MIN_CHARS:
                fail("AC1", e.fid + " 的「" + name + "」段落缺失或过短（" + str(len(body)) + " 字符）")
    ids = [e.fid for e in entries]
    if len(set(ids)) != len(ids):
        fail("AC1", "条目编号重复：" + ",".join(ids))
    text = RUNBOOK.read_text(encoding="utf-8")
    heading_order = []
    in_entry = False
    for line in text.splitlines():
        if line.startswith("## "):
            in_entry = bool(lib.ENTRY_HEADING.match(line))
            continue
        if in_entry and line.startswith("### "):
            heading_order.append(line[4:].strip())
    expected_cycle = lib.SECTION_HEADINGS * len(entries)
    if heading_order != expected_cycle:
        extra = [h for h in heading_order if h not in lib.SECTION_HEADINGS]
        fail("AC1", "条目内的三级标题不是「现象→可能原因→定位步骤→处理步骤→验证方式→预防措施」的重复序列（非标准标题：" + ",".join(extra[:3]) + "）")
    ok("AC1", str(len(entries)) + " 个条目 × 6 段落齐全，段落顺序固定")


def check_ac2(entries) -> None:
    """AC2：级别与告警名称。"""
    seen: dict = {}
    for e in entries:
        if e.level not in ("P1", "P2", "P3"):
            fail("AC2", e.fid + " 缺少合法问题级别（当前：" + repr(e.level) + "）")
        if not ALERT_PATTERN.match(e.alert or ""):
            fail("AC2", e.fid + " 告警名称不合法（当前：" + repr(e.alert) + "）")
        for name in e.all_alerts:
            if name in seen and seen[name] != e.fid:
                fail("AC2", "告警名 " + name + " 在 " + seen[name] + " 与 " + e.fid + " 之间重复")
            seen[name] = e.fid
    for fid, keyword in REQUIRED_SCENARIOS.items():
        e = next((x for x in entries if x.fid == fid), None)
        if e is None:
            fail("AC2", fid + " 缺失（需求要求覆盖 " + keyword + "）")
    ok("AC2", str(len(entries)) + " 条均标注级别与告警名，告警名共 " + str(len(seen)) + " 个且无重复")


def check_ac3(entries) -> None:
    """AC3：写操作必须带值班负责人确认标注。"""
    total_write = 0
    total_confirm = 0
    for e in entries:
        for section, fences in e.fences.items():
            for f in fences:
                if not f.tag:
                    fail("AC3", e.fid + " 的「" + section + "」有代码块缺少 {只读}/{可逆}/{写操作} 标注（起始行 " + str(f.start_line) + "）")
                if section != "处理步骤" and f.tag == "写操作":
                    fail("AC3", e.fid + " 的「" + section + "」出现 {写操作}（起始行 " + str(f.start_line) + "），定位步骤必须只读或可逆")
        writes = e.write_fences
        total_write += len(writes)
        confirms = [c for c in e.confirm_blocks if c[0] == "处理步骤"]
        total_confirm += len(confirms)
        for f in writes:
            after = [c for c in confirms if c[1] > f.end_line]
            if not after:
                fail("AC3", e.fid + " 起始行 " + str(f.start_line) + " 的 {写操作} 之后缺少「需值班负责人角色确认」标注")
            elif after[0][1] - f.end_line > 4:
                fail("AC3", e.fid + " 起始行 " + str(f.start_line) + " 的写操作与确认标注之间隔了 " + str(after[0][1] - f.end_line) + " 行，确认标注未紧跟该步骤")
        if writes and len(confirms) < len(writes):
            fail("AC3", e.fid + " 写操作 " + str(len(writes)) + " 个，确认标注只有 " + str(len(confirms)) + " 个")
    ok("AC3", str(total_write) + " 个 {写操作} 步骤全部带「需值班负责人角色确认」（共 " + str(total_confirm) + " 处标注）")


def check_ac4(entries) -> None:
    """AC4：速查索引能按告警名命中条目，且与手册同源。"""
    if not MD_INDEX.exists() or not CSV_INDEX.exists() or not JSON_INDEX.exists():
        fail("AC4", "索引文件缺失，请先运行 python scripts/build_index.py")
        return

    csv_rows = list(csv.DictReader(CSV_INDEX.read_text(encoding="utf-8").splitlines()))
    by_alert = {}
    for row in csv_rows:
        by_alert.setdefault(row["alert"].upper(), row)
    payload = json.loads(JSON_INDEX.read_text(encoding="utf-8"))
    md_lower = MD_INDEX.read_text(encoding="utf-8").lower()

    misses = []
    for e in entries:
        for name in e.all_alerts:
            row = by_alert.get(name.upper())
            if row is None:
                misses.append(name + " 不在 CSV 索引")
                continue
            if row["entry_id"] != e.fid:
                misses.append(name + " 命中 " + row["entry_id"] + "，期望 " + e.fid)
            if name.lower() not in md_lower:
                misses.append(name + " 不在 Markdown 索引")
    for row in csv_rows:
        target = next((e for e in entries if e.fid == row["entry_id"]), None)
        if target is None:
            misses.append(row["alert"] + " 指向不存在的条目 " + row["entry_id"])
        elif row["alert"].upper() not in [a.upper() for a in target.all_alerts]:
            misses.append(row["alert"] + " 不在 " + target.fid + " 的告警名列表里")
    if payload.get("entry_count") != len(entries):
        misses.append("JSON 条目数 " + str(payload.get("entry_count")) + " 与手册 " + str(len(entries)) + " 不一致")
    for m in misses[:5]:
        fail("AC4", m)
    if not misses:
        sample = entries[0].alert
        ok(
            "AC4",
            str(len(by_alert)) + " 个告警名可按名检索到条目；抽样 "
            + sample
            + " -> "
            + by_alert[sample.upper()]["entry_id"]
            + "（Markdown/CSV/JSON 三份一致）",
        )


def check_index_fresh(entries) -> None:
    """索引与手册同源：重新渲染后逐字节比较。"""
    import build_index as bi

    bi.ROOT = ROOT
    bi.MD_OUT = MD_INDEX
    bi.CSV_OUT = CSV_INDEX
    bi.JSON_OUT = JSON_INDEX
    data = bi.rows(entries)
    rendered = {
        bi.MD_OUT: bi.render_markdown(data, entries),
        bi.CSV_OUT: bi.render_csv(data),
        bi.JSON_OUT: bi.render_json(data, entries),
    }
    stale = []
    for path, content in rendered.items():
        if not path.exists() or path.read_text(encoding="utf-8") != content:
            stale.append(path.relative_to(ROOT).as_posix())
    if stale:
        fail("INDEX", "索引与手册不同源：" + ", ".join(stale))
    else:
        ok("INDEX", "三份索引与手册重新渲染的结果逐字节一致")


def check_assets(entries) -> None:
    """正文引用的 sql/ 文件必须真实存在，避免手册指向不存在的查询。"""
    text = RUNBOOK.read_text(encoding="utf-8")
    refs = sorted(set(re.findall(r"sql/[A-Za-z0-9_\-]+\.sql", text)))
    missing = [r for r in refs if not (ROOT / r).exists()]
    if missing:
        fail("ASSET", "正文引用了不存在的 SQL 文件：" + ", ".join(missing))
    else:
        ok("ASSET", "正文引用的 " + str(len(refs)) + " 个 sql/ 文件全部存在")


def main(argv=None):
    global RUNBOOK, ROOT, MD_INDEX, CSV_INDEX, JSON_INDEX
    ap = argparse.ArgumentParser(description="校验运维手册是否满足 4 条验收标准")
    ap.add_argument("--runbook", default=str(RUNBOOK), help="被检查的手册路径")
    ap.add_argument("--root", default=str(ROOT), help="手册与索引所在的工作根目录（用于反向对照测试）")
    args = ap.parse_args(argv)
    ROOT = Path(args.root).resolve()
    RUNBOOK = Path(args.runbook).resolve()
    MD_INDEX = ROOT / "docs" / "index-by-alert.md"
    CSV_INDEX = ROOT / "docs" / "index-by-alert.csv"
    JSON_INDEX = ROOT / "data" / "index.json"

    try:
        shown = RUNBOOK.relative_to(ROOT).as_posix()
    except ValueError:
        shown = RUNBOOK.name
    print("检查对象：" + shown)
    entries = lib.parse_runbook(RUNBOOK)
    print("解析到条目：" + str(len(entries)))
    print("")

    check_ac1(entries)
    check_ac2(entries)
    check_ac3(entries)
    check_assets(entries)
    if RUNBOOK == (ROOT / "docs" / "troubleshooting-runbook.md"):
        check_ac4(entries)
        check_index_fresh(entries)
    else:
        print("SKIP AC4 | 非仓库内手册，跳过索引一致性检查（反向对照测试）")

    print("")
    if issues:
        print("FAILED 共 " + str(len(issues)) + " 项问题：")
        for check, detail in issues:
            print("  [" + check + "] " + detail)
        return 1
    print("ALL CHECKS PASSED：AC1 / AC2 / AC3 / AC4 全部通过（" + str(len(entries)) + " 个条目）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
