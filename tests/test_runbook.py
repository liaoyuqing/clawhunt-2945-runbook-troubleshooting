# -*- coding: utf-8 -*-
"""单元测试：解析器、校验脚本与索引生成器。

只依赖标准库 unittest，运行：
    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import build_index as bi
import runbook_lib as lib

RUNBOOK = ROOT / "docs" / "troubleshooting-runbook.md"


class TestParser(unittest.TestCase):
    def setUp(self):
        self.entries = lib.parse_runbook(RUNBOOK)

    def test_entry_count(self):
        self.assertGreaterEqual(len(self.entries), 15)

    def test_six_sections_each(self):
        for e in self.entries:
            for name in lib.SECTION_HEADINGS:
                body = "\n".join(e.sections[name]).strip()
                self.assertGreaterEqual(len(body), 40, e.fid + " 的「" + name + "」过短")

    def test_levels_and_alerts(self):
        for e in self.entries:
            self.assertIn(e.level, ("P1", "P2", "P3"), e.fid)
            self.assertRegex(e.alert, r"^[A-Z][A-Z0-9_]+$", e.fid)
            self.assertGreaterEqual(len(e.aliases), 1, e.fid + " 至少应有一个别名")

    def test_alert_uniqueness(self):
        names = []
        for e in self.entries:
            names.extend(e.all_alerts)
        self.assertEqual(len(names), len(set(names)))

    def test_write_fences_have_confirm(self):
        for e in self.entries:
            writes = e.write_fences
            self.assertGreaterEqual(len(writes), 1, e.fid + " 处理步骤应有写操作")
            confirms = [c for c in e.confirm_blocks if c[0] == "处理步骤"]
            self.assertEqual(len(writes), len(confirms), e.fid + " 写操作与确认标注数量不一致")

    def test_locate_has_no_write(self):
        for e in self.entries:
            for section in ("现象", "可能原因", "定位步骤", "验证方式", "预防措施"):
                tags = [f.tag for f in e.fences[section]]
                self.assertNotIn("写操作", tags, e.fid + " 的「" + section + "」不应出现写操作")


class TestIndex(unittest.TestCase):
    def setUp(self):
        self.entries = lib.parse_runbook(RUNBOOK)
        self.rows = bi.rows(self.entries)

    def test_rows_cover_all_alerts(self):
        expected = sum(len(e.all_alerts) for e in self.entries)
        self.assertEqual(len(self.rows), expected)

    def test_csv_matches_rows(self):
        content = bi.render_csv(self.rows)
        parsed = list(csv.DictReader(content.splitlines()))
        self.assertEqual(len(parsed), len(self.rows))
        self.assertEqual(parsed[0]["alert"], self.rows[0]["alert"])

    def test_json_round_trip(self):
        payload = json.loads(bi.render_json(self.rows, self.entries))
        self.assertEqual(payload["entry_count"], len(self.entries))
        self.assertEqual(payload["alert_count"], len(self.rows))
        ids = {e["entry_id"] for e in payload["entries"]}
        self.assertEqual(len(ids), len(self.entries))

    def test_lookup_hits_every_entry(self):
        table = {}
        for e in self.entries:
            for name in e.all_alerts:
                table[name.upper()] = e.fid
        for e in self.entries:
            self.assertEqual(table[e.alert.upper()], e.fid)


class TestChecker(unittest.TestCase):
    def test_checker_passes_on_repo_runbook(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "check_runbook.py")],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("ALL CHECKS PASSED", proc.stdout)

    def test_checker_fails_when_confirm_removed(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            (tmp / "docs").mkdir()
            (tmp / "data").mkdir()
            text = RUNBOOK.read_text(encoding="utf-8")
            idx = text.index("需值班负责人角色确认")
            end = text.index("\n", idx)
            broken = text[:idx] + text[end + 1 :]
            target = tmp / "docs" / "troubleshooting-runbook.md"
            target.write_text(broken, encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "check_runbook.py"),
                 "--runbook", str(target), "--root", str(tmp)],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            self.assertEqual(proc.returncode, 1)
            self.assertIn("AC3", proc.stdout)


if __name__ == "__main__":
    unittest.main()
