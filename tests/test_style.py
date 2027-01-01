"""代码静态规范检查：把 ruff 接入常规测试，本地合并和云端 CI 都会一起卡死。"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _find_ruff() -> str | None:
    cand = Path(sys.executable).with_name("ruff" + (".exe" if sys.platform == "win32" else ""))
    if cand.is_file():
        return str(cand)
    return shutil.which("ruff")


def test_ruff_style_clean():
    ruff = _find_ruff()
    if ruff is None:
        pytest.skip("当前环境未安装 ruff")
    done = subprocess.run(
        [ruff, "check", "src", "tests", "tools", "packaging"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert done.returncode == 0, done.stdout + done.stderr
