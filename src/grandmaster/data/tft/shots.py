"""云顶对局里通过路飞截下的游戏画面：按时间戳关联到对应对局，赛后在「对局」页里直接回看。

与 ``journal.py`` 分开存成 ``tft-shots.json``，不改动 ``tft-journal.json`` 的格式，避免回退旧版本时丢记录。
清空对局记录只清索引，不删玩家硬盘里的图片文件。
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Shot:
    """云顶局内截下的一张画面。"""

    at: float  # 截图时的时间戳（秒）
    file: str  # 截图文件的完整路径
    stage: str = ""  # 截图时所在回合，例如 "4-2"，未读到时为空


class ShotStore:
    """存取 ``tft-shots.json``，按时间旧到新排。只在主线程里用。"""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.items: list[Shot] = []
        self._load()

    def _load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            rows = raw.get("shots", ()) if isinstance(raw, dict) else ()
            self.items = sorted((s for row in rows if (s := _from_json(row)) is not None), key=lambda s: s.at)
        except FileNotFoundError:
            return
        except (OSError, ValueError, KeyError, TypeError):
            self.items = []
            try:
                self.path.replace(self.path.with_suffix(".bad"))
            except OSError:
                pass

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"shots": [asdict(s) for s in self.items]}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    def add(self, shot: Shot) -> None:
        self.items = sorted([*(s for s in self.items if s.at != shot.at or s.file != shot.file), shot], key=lambda s: s.at)
        self._save()

    def prune(self, since: float) -> None:
        kept = [s for s in self.items if s.at >= since]
        if len(kept) != len(self.items):
            self.items = kept
            self._save()

    def clear(self) -> None:
        self.items = []
        self.path.unlink(missing_ok=True)


def _from_json(row: Any) -> Shot | None:
    if not isinstance(row, dict):
        return None
    at, file = row.get("at"), row.get("file")
    if not isinstance(at, (int, float)) or isinstance(at, bool) or not isinstance(file, str) or not file:
        return None
    stage = row.get("stage", "")
    return Shot(float(at), file, stage if isinstance(stage, str) else "")
