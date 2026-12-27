"""出错时存在本机的记录，一次一个文件夹：

- ``report.json``  什么时候、在哪里、出了什么错
- ``state.json``   当时的状态（``services/feedback_state.py``）
- ``log.txt``      最近的运行日志
- ``*.jpg / *.png``  当时的游戏画面和自己的窗口

只留最近 30 份，不上传。要发给别人看时打包成一个文件（:meth:`Reports.pack`）。
"""

from __future__ import annotations

import json
import shutil
import time
import zipfile
from dataclasses import asdict, dataclass, fields
from pathlib import Path

REPORT, STATE, LOG = "report.json", "state.json", "log.txt"
KEEP = 30


@dataclass(frozen=True)
class Report:
    id: str  # 「20261226-190233」，也是文件夹的名字
    at: float
    where: str = ""  # 「大乱斗游戏中」
    what: str = ""  # 出了什么错


def write_json(path: Path, value) -> None:
    """先写到旁边再换过去，写到一半断电不会留下坏文件。"""
    draft = path.with_name(path.name + ".tmp")
    draft.write_text(json.dumps(value, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    draft.replace(path)


class Reports:
    """只在主线程里用（:meth:`pack` 除外）。"""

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

    def new_id(self, now: float) -> str:
        base = name = time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
        n = 1
        while self.path(name).exists():
            n += 1
            name = f"{base}-{n}"
        return name

    def add(self, report: Report) -> None:
        """文件夹里别的都写好以后再加。太多了就去掉最早的。"""
        self.path(report.id).mkdir(parents=True, exist_ok=True)
        write_json(self.path(report.id) / REPORT, asdict(report))
        self.items = sorted([report, *self.items], key=lambda r: r.id, reverse=True)
        for old in self.items[KEEP:]:
            shutil.rmtree(self.path(old.id), ignore_errors=True)
        self.items = self.items[:KEEP]

    def clear(self) -> None:
        """只删自己列着的和打包好的，文件夹里别的东西不动。"""
        for report in self.items:
            shutil.rmtree(self.path(report.id), ignore_errors=True)
        for package in self.folder.glob("*.zip"):
            package.unlink(missing_ok=True)
        self.items = []

    def pack(self, ids: list[str], now: float) -> Path:
        """这几份打包成一个文件，放在同一个文件夹里，返回它。以前打包的换掉。可以在后台线程里做。"""
        target = self.folder / f"Grandmaster-{time.strftime('%Y%m%d-%H%M%S', time.localtime(now))}.zip"
        draft = target.with_suffix(".tmp")
        with zipfile.ZipFile(draft, "w", zipfile.ZIP_DEFLATED) as out:
            for name in ids:
                for path in sorted(self.path(name).glob("*")):
                    if path.is_file() and path.suffix != ".tmp":
                        out.write(path, f"{name}/{path.name}")
        for old in self.folder.glob("*.zip"):
            old.unlink(missing_ok=True)
        draft.replace(target)
        return target
