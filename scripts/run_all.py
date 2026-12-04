# -*- coding: utf-8 -*-
"""一条命令跑完本仓库的全部校验，并把真实输出写入 evidence/logs/。

用法（在仓库根目录）：
    python scripts/run_all.py
退出码：任一步骤失败即返回 1；全部通过返回 0。

每个步骤的输出同时打到控制台和 evidence/logs/<步骤名>.log，
日志头部记录命令、退出码、耗时、Python 版本与执行时间，
便于在交付正文里按文件名引用真实证据。
"""

from __future__ import annotations

import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG_DIR = ROOT / "evidence" / "logs"

STEPS = [
    ("01-build-index", ["scripts/build_index.py"]),
    ("02-check-runbook", ["scripts/check_runbook.py"]),
    ("03-unit-tests", ["-m", "unittest", "discover", "-s", "tests", "-v"]),
    ("04-negative-control", ["scripts/negative_control.py"]),
    ("05-lookup-sample", ["scripts/lookup_alert.py", "REDIS_MEMORY_HIGH", "AI_ASSIST_DEGRADED", "DISK_USAGE_HIGH"]),
    ("06-hygiene", ["scripts/hygiene_check.py"]),
]


def python_version() -> str:
    return sys.version.split()[0]


def main() -> int:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    failed = []
    for name, args in STEPS:
        cmd = [sys.executable, *args]
        started = time.perf_counter()
        proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace")
        elapsed = time.perf_counter() - started
        output = (proc.stdout or "") + (proc.stderr or "")
        header = "\n".join(
            [
                "# 命令：python " + " ".join(args),
                "# 退出码：" + str(proc.returncode),
                "# 耗时：" + format(elapsed, ".2f") + " 秒",
                "# 时间：" + datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z"),
                "# Python：" + python_version(),
                "",
            ]
        )
        log_path = LOG_DIR / (name + ".log")
        log_path.write_text(header + output, encoding="utf-8")

        print("=== " + name + " === 退出码 " + str(proc.returncode) + "，耗时 " + format(elapsed, ".2f") + " 秒")
        print(output.rstrip())
        print("")
        if proc.returncode != 0:
            failed.append(name)

    if failed:
        print("FAILED：" + str(len(failed)) + " 个步骤失败（" + ", ".join(failed) + "），日志见 evidence/logs/")
        return 1
    print("ALL STEPS PASSED：" + str(len(STEPS)) + " 个步骤全部退出码 0，日志见 evidence/logs/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
