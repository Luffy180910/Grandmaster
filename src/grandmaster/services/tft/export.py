"""把自己的云顶对局存成 CSV，用 Excel、WPS 打开。不依赖 Qt。"""

from __future__ import annotations

import csv
from pathlib import Path

from grandmaster.engine.tft.table import Sheet

ROUNDS = "-每回合"  # 第二个文件叫什么：「对局.csv」旁边放一个「对局-每回合.csv」


def rounds_path(path: Path) -> Path:
    return path.with_name(f"{path.stem}{ROUNDS}{path.suffix}")


def export(path: Path, games: Sheet, rounds: Sheet) -> None:
    """写两个文件。写不了时报 OSError，原来的两个都还在，也不会留下写了一半的。"""
    jobs = [(path, games), (rounds_path(path), rounds)]
    for target, _ in jobs:
        if target.exists():  # 正在 Excel 里开着的写不动。两个都先试，不然会换掉一个、留下一个旧的
            target.open("ab").close()
    drafts = [target.with_name(target.name + ".tmp") for target, _ in jobs]
    try:
        for draft, (_, sheet) in zip(drafts, jobs):
            with draft.open("w", encoding="utf-8-sig", newline="") as f:  # 开头带 BOM，Excel 才知道是 UTF-8，不然中文是乱码
                csv.writer(f).writerows(sheet)
        for draft, (target, _) in zip(drafts, jobs):
            draft.replace(target)
    finally:
        for draft in drafts:
            draft.unlink(missing_ok=True)
