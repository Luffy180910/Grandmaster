"""不带参数运行 ``render_ui.py`` 时用的两样：真实的数据和图标，还有改之前画出来的样子。"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from mac_toolbox import HOME, ROOT, fresh
from pack_mac import data_of, last_release

WEEK = 7 * 86400


def released_data() -> Path:
    """上一个正式版里带的那份：两个模式的数据、统计和图标都有，国内也下得到。一周内下过的直接用，不联网。"""
    have = [d for d in HOME.glob("releases/data-*/lib/app/data") if age(d) < WEEK]
    return min(have, key=age) if have else data_of(last_release(HOME / "releases"))


def drawn_before(data: Path, size: list[str]) -> Path:
    """从 main 分出来的那一刻画成什么样。画过就直接用，几个对话共用一份。"""
    commit, version = git("merge-base", "HEAD", "origin/main"), git("tag", "--list", "v*", "--sort=-v:refname").split()[0]  # 图上写着版本号
    folder = HOME / "ui" / "-".join((commit[:9], version, data.parents[2].name, *size[1::2]))
    if folder.exists():
        folder.touch()
        return folder
    print("先把改之前的画一遍，以后就不用了……", flush=True)
    for old in folder.parent.glob("*"):
        if age(old) > WEEK:  # 一周没用到了
            shutil.rmtree(old)
    with tempfile.TemporaryDirectory() as tmp, fresh(folder) as draft:
        code = Path(tmp) / "code"
        git("worktree", "add", "-q", "--detach", str(code), commit)
        try:
            subprocess.run([sys.executable, "tools/render_ui.py", data, draft, "--icons", data / "icons", "--tft", data / "tft", "--full", *size],
                           cwd=code, check=True, stdout=subprocess.DEVNULL)
        finally:
            git("worktree", "remove", "--force", str(code))
    return folder


def age(path: Path) -> float:
    return time.time() - path.stat().st_mtime


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, encoding="utf-8").stdout.strip()
