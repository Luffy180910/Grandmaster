"""装备的一行。大乱斗的出装和云顶的弈子装备都用这两种，看法一样：左边是什么，右边是多少人做、好多少。"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QFontMetrics, QPainter
from PySide6.QtWidgets import QSizePolicy

from grandmaster.ui.icons import IconCache
from grandmaster.ui.theme import Theme
from grandmaster.ui.widgets.icons import IconWidget, paint_item_icon

ICON = 32


@dataclass(frozen=True)
class Gear:
    name: str
    icon: str
    owned: bool = False


def wrap_names(names: list[str], fm: QFontMetrics, room: float, lines_max: int = 2) -> str:
    """把几个名字用顿号连起来，放不下时在顿号后面换行，不把一个名字拆成两半。"""
    lines, cur = [], ""
    for i, name in enumerate(names):
        part = name + ("、" if i < len(names) - 1 else "")
        if cur and fm.horizontalAdvance(cur + part) > room:
            lines.append(cur)
            cur = ""
        cur += part
    lines.append(cur)
    fits = len(lines) <= lines_max and all(fm.horizontalAdvance(x) <= room for x in lines)
    return "\n".join(lines) if fits else ""  # 太窄时只留图标，名字在悬停提示里


class GearRow(IconWidget):
    """一件装备：图标、名字（和一行说明），右边是多少人做、比平均好多少。"""

    H, NAME_X, SHARE_W = 46, ICON + 12, 78

    def __init__(self, theme: Theme, icons: IconCache | None, gear: Gear, share: str, value: str, delta: float,
                 note: str = "", note_strong: bool = False, value_w: int = 60) -> None:
        """value：写出来的数字，按 delta 的正负上色。note_strong：说明是推荐的理由，写得深一点。"""
        super().__init__(theme, icons)
        self.gear, self.share, self.value, self.delta = gear, share, value, delta
        self.note, self.note_strong, self.value_w = note, note_strong, value_w
        self.setFixedHeight(self.H)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def _on_icon(self, url: str) -> None:
        if url == self.gear.icon:
            self.update()

    def name_room(self) -> int:
        """名字最多写多宽。"""
        return self.width() - self.NAME_X - self.SHARE_W - self.value_w

    def paintEvent(self, event) -> None:  # noqa: N802
        t, g = self.theme, self.gear
        p = QPainter(self)
        w, h, room = self.width(), self.height(), self.name_room()
        paint_item_icon(p, t, self.icons, QRectF(0, (h - ICON) / 2, ICON, ICON), g.name, g.icon, g.owned)
        p.setFont(t.font("cell"))
        p.setPen(t.color("ink"))
        name = QFontMetrics(p.font()).elidedText(g.name + ("（已做）" if g.owned else ""), Qt.ElideRight, room)
        if self.note:
            p.drawText(QRectF(self.NAME_X, 4, room, h / 2 - 2), Qt.AlignLeft | Qt.AlignVCenter, name)
            p.setFont(t.font("small"))
            p.setPen(t.color("ink-2" if self.note_strong else "fig-cap-ink"))
            p.drawText(QRectF(self.NAME_X, h / 2, room, h / 2 - 5), Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetrics(p.font()).elidedText(self.note, Qt.ElideRight, room))
        else:
            p.drawText(QRectF(self.NAME_X, 0, room, h), Qt.AlignLeft | Qt.AlignVCenter, name)
        p.setFont(t.font("small"))
        p.setPen(t.color("fig-cap-ink"))
        p.drawText(QRectF(w - self.value_w - self.SHARE_W, 0, self.SHARE_W - 4, h), Qt.AlignRight | Qt.AlignVCenter, self.share)
        p.setFont(t.font("data"))
        p.setPen(t.delta_color(self.delta))
        p.drawText(QRectF(w - self.value_w, 0, self.value_w, h), Qt.AlignRight | Qt.AlignVCenter, self.value)
        p.end()


class GearSetRow(IconWidget):
    """几件一起出的一套：图标、名字，右边是成绩和多少人这样出。"""

    H, STEP = 58, ICON + 5

    def __init__(self, theme: Theme, icons: IconCache | None, gears: list[Gear], value: str, caption: str, best: bool,
                 delta: float | None = None, value_w: int = 116) -> None:
        """best：推荐的那一套，数字用强调色。delta：给了就按好坏上色，不用强调色。"""
        super().__init__(theme, icons)
        self.gears, self.value, self.caption = gears, value, caption
        self.best, self.delta, self.value_w = best, delta, value_w
        self.setFixedHeight(self.H)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        w, h = self.width(), self.height()
        for i, g in enumerate(self.gears):
            paint_item_icon(p, t, self.icons, QRectF(i * self.STEP, (h - ICON) / 2, ICON, ICON), g.name, g.icon, g.owned)
        x = len(self.gears) * self.STEP + 9
        room = w - x - self.value_w - 6
        names = [g.name for g in self.gears]
        p.setFont(t.font("note"))
        text = wrap_names(names, QFontMetrics(p.font()), room)
        if not text:  # 窗口窄时字小一号，写成三行
            p.setFont(t.font("small"))
            text = wrap_names(names, QFontMetrics(p.font()), room, 3)
        p.setPen(t.color("ink" if self.best else "ink-2"))
        p.drawText(QRectF(x, 0, room, h), Qt.AlignLeft | Qt.AlignVCenter, text)
        p.setFont(t.font("stat", 18))
        p.setPen(t.color("accent" if self.best else "ink") if self.delta is None else t.delta_color(self.delta))
        p.drawText(QRectF(w - self.value_w, 7, self.value_w, 24), Qt.AlignRight | Qt.AlignVCenter, self.value)
        p.setFont(t.font("small"))
        p.setPen(t.color("fig-cap-ink"))
        p.drawText(QRectF(w - self.value_w, 32, self.value_w, 18), Qt.AlignRight | Qt.AlignVCenter, self.caption)
        p.end()
