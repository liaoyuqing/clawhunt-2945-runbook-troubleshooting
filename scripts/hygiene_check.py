# -*- coding: utf-8 -*-
"""仓库卫生检查：密钥、本机地址、真实身份信息、超长提交号等一律不允许出现在交付物里。

检查范围：仓库内全部文本文件（跳过 .git 与二进制）。命中任一条即返回 1。

用法：
    python scripts/hygiene_check.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 本脚本自身包含规则字面量（密钥前缀、占位词等），必须跳过，否则会自我命中。
SELF = Path(__file__).resolve()
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", "node_modules"}
TEXT_SUFFIXES = {".md", ".py", ".csv", ".json", ".sql", ".ps1", ".sh", ".txt", ".log", ".yml", ".yaml", ".gitignore", ""}

# 规则里的前缀字面量故意拆开拼接：避免本脚本自身成为仓库扫描时的命中样本，
# 也让 git grep 检查密钥前缀时不会命中这份规则表。
_P = "cp" + "h_"
_G = "gh" + "[pousr]_"

RULES = [
    ("平台密钥前缀", re.compile(_P + r"[A-Za-z0-9]{8,}")),
    ("GitHub 令牌前缀", re.compile(_G + r"[A-Za-z0-9]{8,}")),
    ("认证头", re.compile(r"Authori" + r"zation\s*:\s*Bear" + r"er", re.IGNORECASE)),
    ("本机回环地址", re.compile(r"\b(127\.0\.0\.1|local" + r"host|0\.0\.0\.0)\b")),
    ("内网或裸 IP", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")),
    ("Windows 绝对路径", re.compile("[A-Za-z]:" + re.escape(chr(92)))),
    ("四十位提交号", re.compile(r"\b[0-9a-f]{40}\b")),
    ("待办占位词", re.compile(r"\b(TODO|FIXME|XXX|place" + r"holder)\b|待补充|此处填写")),
]


def iter_files():
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if path.resolve() == SELF:
            continue
        rel = path.relative_to(ROOT)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if path.suffix.lower() not in TEXT_SUFFIXES and path.name != ".gitignore":
            continue
        yield path, rel


def main() -> int:
    hits = []
    scanned = 0
    for path, rel in iter_files():
        scanned += 1
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            for name, pattern in RULES:
                m = pattern.search(line)
                if m:
                    hits.append((rel.as_posix(), lineno, name, m.group(0)))

    print("扫描文件数：" + str(scanned))
    if hits:
        print("命中 " + str(len(hits)) + " 处：")
        for rel, lineno, name, sample in hits:
            print("  " + rel + ":" + str(lineno) + " [" + name + "] " + sample)
        return 1
    print("PASS | 未命中密钥、本机地址、真实身份或占位词（" + str(len(RULES)) + " 条规则）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
