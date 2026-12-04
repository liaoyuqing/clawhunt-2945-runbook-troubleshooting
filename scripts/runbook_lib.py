# -*- coding: utf-8 -*-
"""运行手册解析库：把 docs/troubleshooting-runbook.md 解析成结构化条目。

只做解析，不做校验；校验规则在 check_runbook.py，索引生成在 build_index.py，
两者共用这里的解析结果，保证「索引」与「条目」永远同源。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

ENTRY_HEADING = re.compile(r"^## (F[0-9]{2}) (.+?)\s*$")
SECTION_HEADINGS = ["现象", "可能原因", "定位步骤", "处理步骤", "验证方式", "预防措施"]
FENCE_OPEN = re.compile(r"^`{3,}([A-Za-z0-9]*)s*(?:\{(只读|可逆|写操作)\})?s*$".replace("s*", "[ ]*"))
CONFIRM_PREFIX = "需值班负责人角色确认"
LEVEL_LINE = re.compile(r"^- 问题级别：\s*(P[123])\s*$")
ALERT_LINE = re.compile(r"^- 告警名称：\s*`([A-Za-z][A-Za-z0-9_]+)`\s*$")
ALIAS_LINE = re.compile(r"^- 告警别名：\s*(.+?)\s*$")
BACKTICK = re.compile(r"`([^`]+)`")


@dataclass
class Fence:
    """一个代码块：语言、执行性质、内容行、起止行号（1 基）。"""

    lang: str
    tag: str
    body: list
    start_line: int
    end_line: int
    section: str = ""


@dataclass
class Entry:
    """一个故障条目。"""

    fid: str
    title: str
    level: str
    alert: str
    aliases: list
    sections: dict
    fences: dict
    confirm_blocks: list
    start_line: int = 0

    @property
    def all_alerts(self):
        return [self.alert] + list(self.aliases)

    @property
    def write_fences(self):
        return [f for f in self.fences.get("处理步骤", []) if f.tag == "写操作"]


def _is_fence_marker(line: str) -> bool:
    s = line.strip()
    return s.startswith("```")


def parse_runbook(path) -> list:
    """解析整份手册，返回按文件顺序排列的条目列表。"""
    text = Path(path).read_text(encoding="utf-8")
    lines = text.splitlines()
    entries = []
    current = None
    section = None
    fence = None

    for idx, raw in enumerate(lines, start=1):
        line = raw.rstrip()

        if fence is not None:
            if _is_fence_marker(line):
                fence.end_line = idx
                current.fences.setdefault(fence.section, []).append(fence)
                fence = None
            else:
                fence.body.append(raw)
            continue

        if _is_fence_marker(line):
            m = FENCE_OPEN.match(line.strip())
            tag = m.group(2) if m else ""
            lang = (m.group(1) if m else "") or ""
            if current is None or section is None:
                fence = None
                continue
            fence = Fence(lang=lang, tag=tag, body=[], start_line=idx, end_line=idx, section=section)
            continue

        m = ENTRY_HEADING.match(line)
        if m:
            current = Entry(
                fid=m.group(1),
                title=m.group(2).strip(),
                level="",
                alert="",
                aliases=[],
                sections={name: [] for name in SECTION_HEADINGS},
                fences={name: [] for name in SECTION_HEADINGS},
                confirm_blocks=[],
                start_line=idx,
            )
            entries.append(current)
            section = None
            continue

        if line.startswith("## "):
            current = None
            section = None
            continue

        if line.startswith("### "):
            name = line[4:].strip()
            section = name if name in SECTION_HEADINGS else None
            continue

        if current is None:
            continue

        if section is None:
            lm = LEVEL_LINE.match(line)
            if lm:
                current.level = lm.group(1)
                continue
            am = ALERT_LINE.match(line)
            if am:
                current.alert = am.group(1)
                continue
            xm = ALIAS_LINE.match(line)
            if xm:
                current.aliases = BACKTICK.findall(xm.group(1))
                continue
            continue

        current.sections[section].append(line)
        if line.strip().startswith(">") and CONFIRM_PREFIX in line:
            current.confirm_blocks.append((section, idx, line.strip()))

    return entries


def load(path):
    """解析并做最小完整性整理，返回 (条目列表, 原始行)。"""
    text = Path(path).read_text(encoding="utf-8")
    return parse_runbook(path), text.splitlines()
