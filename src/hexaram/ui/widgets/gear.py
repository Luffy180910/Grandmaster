"""装备的一行。大乱斗的出装和云顶的弈子装备都用这两种，看法一样：左边是什么，右边是多少人做、好多少。"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import QSizePolicy

from hexaram.ui.icons import IconCache
from hexaram.ui.theme import Theme
from hexaram.ui.widgets.icons import IconWidget, paint_item_icon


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

    H = 46

    def __init__(self, theme: Theme, icons: IconCache | None, gear: Gear, share: str, value: str, delta: float,
                 note: str = "", note_strong: bool = False, value_w: int = 60) -> None:
        """value：写出来的数字，按 delta 的正负上色。note_strong：说明是推荐的理由，用推荐色。"""
        super().__init__(theme, icons)
        self.gear, self.share, self.value, self.delta = gear, share, value, delta
        self.note, self.note_strong, self.value_w = note, note_strong, value_w
        self.setFixedHeight(self.H)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def _on_icon(self, url: str) -> None:
        if url == self.gear.icon:
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        t, g = self.theme, self.gear
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        paint_item_icon(p, t, self.icons, QRectF(0, (h - 34) / 2, 34, 34), g.name, g.icon, g.owned, 6)
        x, right = 46, self.value_w + 72
        room = w - x - right
        p.setFont(t.font("ui", 14))
        p.setPen(t.color("chalk"))
        name = QFontMetrics(p.font()).elidedText(g.name + ("（已做）" if g.owned else ""), Qt.ElideRight, int(room))
        if self.note:
            p.drawText(QRectF(x, 3, room, h / 2), Qt.AlignLeft | Qt.AlignVCenter, name)
            p.setFont(t.font("ui", 12))
            p.setPen(t.color("brass") if self.note_strong else t.color("dim"))
            p.drawText(QRectF(x, h / 2, room, h / 2 - 4), Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetrics(p.font()).elidedText(self.note, Qt.ElideRight, int(room)))
        else:
            p.drawText(QRectF(x, 0, room, h), Qt.AlignLeft | Qt.AlignVCenter, name)
        p.setFont(t.font("ui", 12))
        p.setPen(t.color("dim"))
        p.drawText(QRectF(w - right, 0, 70, h), Qt.AlignRight | Qt.AlignVCenter, self.share)
        p.setFont(t.font("num", 14, QFont.DemiBold))
        p.setPen(t.delta_color(self.delta))
        p.drawText(QRectF(w - self.value_w, 0, self.value_w, h), Qt.AlignRight | Qt.AlignVCenter, self.value)
        p.end()


class GearSetRow(IconWidget):
    """几件一起出的一套：图标、名字，右边是成绩和多少人这样出。最好的一套用推荐色。"""

    H = 58

    def __init__(self, theme: Theme, icons: IconCache | None, gears: list[Gear], value: str, caption: str, best: bool,
                 delta: float | None = None, value_w: int = 116) -> None:
        """delta：给了就按好坏上色（绿 / 红），不给就是普通文字。"""
        super().__init__(theme, icons)
        self.gears, self.value, self.caption = gears, value, caption
        self.best, self.delta, self.value_w = best, delta, value_w
        self.setFixedHeight(self.H)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        x = 0.0
        for g in self.gears:
            paint_item_icon(p, t, self.icons, QRectF(x, (h - 34) / 2, 34, 34), g.name, g.icon, g.owned, 6)
            x += 41
        right = self.value_w
        room = w - x - 12 - right
        names = [g.name for g in self.gears]
        p.setFont(t.font("ui", 13))
        text = wrap_names(names, QFontMetrics(p.font()), room)
        if not text:  # 窗口窄时字小一号，写成三行
            p.setFont(t.font("ui", 12))
            text = wrap_names(names, QFontMetrics(p.font()), room, 3)
        p.setPen(t.color("chalk") if self.best else t.color("fog"))
        p.drawText(QRectF(x + 8, 0, room, h), Qt.AlignLeft | Qt.AlignVCenter, text)
        p.setFont(t.font("num", 18, QFont.DemiBold))
        plain = t.color("brass") if self.best else t.color("chalk")
        p.setPen(plain if self.delta is None else t.delta_color(self.delta))
        p.drawText(QRectF(w - right, 6, right, 24), Qt.AlignRight | Qt.AlignVCenter, self.value)
        p.setFont(t.font("ui", 12))
        p.setPen(t.color("dim"))
        p.drawText(QRectF(w - right, 31, right, 18), Qt.AlignRight | Qt.AlignVCenter, self.caption)
        p.end()
