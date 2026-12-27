"""记下的问题，一个问题一个文件夹：

- ``report.json``  什么时候、在哪里、哪里不对、传上去没有
- ``state.json``   当时的状态（``services/feedback_state.py``）
- ``log.txt``      最近的运行日志
- ``*.jpg / *.png``  当时的游戏画面和自己的窗口

文件夹整个可以直接拿去看，不靠别的文件。只在主线程里用（:func:`write_files` 除外）。
"""

from __future__ import annotations

import json
import shutil
import time
import zipfile
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path

REPORT, STATE, LOG = "report.json", "state.json", "log.txt"
KEEP_SENT = 20  # 传上去的只在本机留最近这么多个，没传的一直留着


@dataclass(frozen=True)
class Report:
    id: str  # 「20261226-190233」，也是文件夹的名字
    at: float
    where: str = ""  # 「大乱斗游戏中」
    note: str = ""  # 哪里不对，玩家写的
    sent: float = 0.0  # 什么时候传上去的，0 是没传；传完又改了说明，变回 0


def write_json(path: Path, value) -> None:
    """先写到旁边再换过去，写到一半断电不会留下坏文件。"""
    draft = path.with_name(path.name + ".tmp")
    draft.write_text(json.dumps(value, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    draft.replace(path)


class Reports:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.items: list[Report] = []  # 新的在前
        known = {f.name for f in fields(Report)}
        for path in sorted(folder.glob(f"*/{REPORT}"), reverse=True):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                self.items.append(Report(**{**{k: v for k, v in raw.items() if k in known}, "id": path.parent.name}))
            except (OSError, ValueError, TypeError, AttributeError):
                continue  # 坏了的不列出来，文件夹还在

    def path(self, report_id: str) -> Path:
        return self.folder / report_id

    def get(self, report_id: str) -> Report | None:
        return next((r for r in self.items if r.id == report_id), None)

    def new_id(self, now: float) -> str:
        base = name = time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
        n = 1
        while self.path(name).exists():
            n += 1
            name = f"{base}-{n}"
        return name

    def put(self, report: Report) -> None:
        """新加一个，或者换掉同一个。"""
        write_json(self.path(report.id) / REPORT, asdict(report))
        self.items = sorted([report, *(r for r in self.items if r.id != report.id)], key=lambda r: r.id, reverse=True)

    def write_note(self, report_id: str, note: str) -> bool:
        """改说明，返回变了没有。传过的要重新传。"""
        report = self.get(report_id)
        if report is None or report.note == note:
            return False
        self.put(replace(report, note=note, sent=0.0))
        return True

    def mark_sent(self, report: Report, now: float) -> None:
        """传的时候又改了说明的不算传过，删掉了的不管。"""
        if self.get(report.id) == report:
            self.put(replace(report, sent=now))
            for old in [r for r in self.items if r.sent][KEEP_SENT:]:
                self.delete(old.id)

    def delete(self, report_id: str) -> None:
        if self.get(report_id) is None:  # 只删自己列着的，免得把整个文件夹删了
            return
        shutil.rmtree(self.path(report_id), ignore_errors=True)
        self.items = [r for r in self.items if r.id != report_id]


def pack(folder: Path, target: Path) -> None:
    """一个问题的文件夹压成一个文件。"""
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as out:
        for path in sorted(folder.iterdir()):
            if path.is_file() and path.suffix != ".tmp":
                out.write(path, path.name)
