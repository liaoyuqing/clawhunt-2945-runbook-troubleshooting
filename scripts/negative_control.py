# -*- coding: utf-8 -*-
"""反向对照测试：故意破坏手册的某一条约束，证明 check_runbook.py 会变红。

每个用例从 docs/troubleshooting-runbook.md 派生一份临时副本，只破坏一处，
再在临时目录里跑 check_runbook.py，期望退出码为 1 且输出里出现指定的检查项。
全部用例都如预期变红，脚本返回 0；只要有一个用例没有变红（说明校验是摆设），返回 1。

用法：
    python scripts/negative_control.py
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNBOOK = ROOT / "docs" / "troubleshooting-runbook.md"
SCRIPTS = ("runbook_lib.py", "build_index.py", "check_runbook.py")


def run_checker(root: Path, runbook: Path):
    """在指定根目录下跑 check_runbook.py，返回 (退出码, 合并输出)。"""
    proc = subprocess.run(
        [sys.executable, str(root / "scripts" / "check_runbook.py"), "--runbook", str(runbook), "--root", str(root)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def build_case(tmp: Path, mutate):
    """复制一份可校验的工作目录并施加破坏，索引按破坏后的手册重新生成。

    返回 (根目录, 手册路径)。索引重新生成是为了让失败只可能来自 mutate 本身，
    而不是「索引陈旧」这一无关原因（索引陈旧由 stale_index 用例单独覆盖）。
    """
    work = tmp
    (work / "docs").mkdir(parents=True, exist_ok=True)
    (work / "data").mkdir(parents=True, exist_ok=True)
    (work / "scripts").mkdir(parents=True, exist_ok=True)
    for name in SCRIPTS:
        shutil.copy2(ROOT / "scripts" / name, work / "scripts" / name)
    runbook = work / "docs" / "troubleshooting-runbook.md"
    runbook.write_text(mutate(RUNBOOK.read_text(encoding="utf-8")), encoding="utf-8")
    subprocess.run(
        [sys.executable, str(work / "scripts" / "build_index.py")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return work, runbook


def entry_span(text: str, fid: str):
    """返回某条目在全文中的 [起, 止) 区间。"""
    start = text.index("## " + fid + " ")
    m = re.search(r"^## F[0-9]{2} ", text[start + 4 :], flags=re.M)
    end = start + 4 + m.start() if m else len(text)
    return start, end


def drop_section(text: str, fid: str, heading: str) -> str:
    """删掉某条目的某个三级段落（连同其正文），制造段落缺失。"""
    s, e = entry_span(text, fid)
    block = text[s:e]
    idx = block.index("### " + heading)
    return text[: s + idx] + text[e:]


def drop_entry(text: str, fid: str) -> str:
    """整条删除某条目，制造条目数不足。"""
    s, e = entry_span(text, fid)
    return text[:s] + text[e:]


def drop_line(text: str, fid: str, needle: str) -> str:
    """删掉某条目内第一行包含 needle 的行。"""
    s, e = entry_span(text, fid)
    block = text[s:e]
    i = block.index(needle)
    line_start = block.rindex("\n", 0, i) + 1
    line_end = block.index("\n", i)
    return text[: s + line_start] + text[s + line_end + 1 :]


def retag_fence(text: str, fid: str, before_heading: str, new_tag: str) -> str:
    """把某条目某个段落里的第一个 {只读} 代码块改成 new_tag。"""
    s, e = entry_span(text, fid)
    block = text[s:e]
    cut = block.index("### " + before_heading)
    head, tail = block[:cut], block[cut:]
    head = head.replace("{只读}", new_tag, 1)
    return text[:s] + head + tail + text[e:]


CASES = [
    ("drop_section_prevention", "AC1", lambda t: drop_section(t, "F07", "预防措施")),
    ("drop_entry_f15", "AC1", lambda t: drop_entry(t, "F15")),
    ("drop_level_f03", "AC2", lambda t: drop_line(t, "F03", "- 问题级别：")),
    ("duplicate_alert_f11", "AC2", lambda t: t.replace(
        "- 告警名称：" + chr(96) + "WX_SUBSCRIBE_SEND_FAILED" + chr(96),
        "- 告警名称：" + chr(96) + "QUEUE_BACKLOG_HIGH" + chr(96),
        1,
    )),
    ("drop_confirm_f08", "AC3", lambda t: drop_line(t, "F08", "需值班负责人角色确认")),
    ("write_in_locate_f13", "AC3", lambda t: retag_fence(t, "F13", "处理步骤", "{写操作}")),
]


def main() -> int:
    failures = []
    total = 0
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        for name, expect, mutate in CASES:
            total += 1
            work, runbook = build_case(tmp / name, mutate)
            code, output = run_checker(work, runbook)
            if code == 1 and ("[" + expect + "]") in output:
                print("RED AS EXPECTED | " + name + " | 退出码 1 | 失败项 " + expect)
            else:
                print("NOT RED | " + name + " | 退出码 " + str(code) + " | 期望失败项 " + expect)
                failures.append(name)
            shutil.rmtree(work, ignore_errors=True)

        total += 1
        work, runbook = build_case(tmp / "stale_index", lambda t: t)
        index_file = work / "docs" / "index-by-alert.csv"
        index_file.write_text(index_file.read_text(encoding="utf-8").replace("F05", "F09", 1), encoding="utf-8")
        code, output = run_checker(work, runbook)
        if code == 1 and "[AC4]" in output:
            print("RED AS EXPECTED | stale_index | 退出码 1 | 失败项 AC4")
        else:
            print("NOT RED | stale_index | 退出码 " + str(code) + " | 期望失败项 AC4")
            failures.append("stale_index")
        shutil.rmtree(work, ignore_errors=True)

    print("")
    print("反向对照用例：" + str(total) + " 个，按预期变红 " + str(total - len(failures)) + " 个")
    if failures:
        print("未变红的用例：" + ", ".join(failures))
        return 1
    print("全部用例均按预期变红，说明校验脚本不是摆设。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
