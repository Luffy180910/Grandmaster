"""蜂窝墙：大乱斗首页的英雄，云顶的弈子也用它排（见 ``tft/units.py``）。"""

from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QScrollArea, QSizePolicy, QToolTip, QWidget

from hexaram.data.icon_urls import champion_icon_url
from hexaram.ui.icons import IconCache
from hexaram.ui.theme import Theme, hex_path
from hexaram.ui.widgets.icons import paint_hex_icon
from hexaram.ui.wording import games_text, search_key


@dataclass(frozen=True)
class WallChampion:
    id: int
    name: str
    title: str
    win_rate: float
    games: int


@dataclass
class _Cell:
    champ: WallChampion
    center: QPointF


class HexWall(QWidget):
    """全部英雄的六边形头像，按胜率从高到低分组，像蜂窝一样错开排列。点一个英雄就切到他。"""

    clicked = Signal(int)
    R = 30.0  # 六边形半径
    GAP = 2.6
    LABEL_W = 96
    GROUP_GAP = 20
    NOUN = "英雄"
    BANDS = ((0.55, "55% 以上"), (0.53, "53–55%"), (0.51, "51–53%"), (0.49, "49–51%"), (0.47, "47–49%"), (0.0, "47% 以下"))

    def __init__(self, theme: Theme, icons: IconCache | None) -> None:
        super().__init__()
        self.theme, self.icons = theme, icons
        self.champions: list[WallChampion] = []
        self.query = ""
        self.selected: int | None = None
        self._cells: list[_Cell] = []
        self._labels: list[tuple[float, str, int]] = []
        self._hover = -1
        self._focus = -1
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("全部英雄，按胜率分组")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        if icons is not None:
            icons.loaded.connect(self._on_icon)

    def set_champions(self, champions: list[WallChampion]) -> None:
        self.champions = sorted(champions, key=lambda c: -c.win_rate)
        self._layout_cells()

    def set_query(self, text: str) -> None:
        self.query = search_key(text)
        self.update()

    def set_selected(self, champion_id: int | None) -> None:
        self.selected = champion_id
        self.update()

    def matches(self, champ: WallChampion) -> bool:
        return not self.query or self.query in search_key(champ.name) or self.query in search_key(champ.title)

    def first_match(self) -> WallChampion | None:
        return next((c for c in self.champions if self.matches(c)), None) if self.query else None

    # ------------------------------------------------------------------ 排版
    def groups(self) -> list[tuple[str, list[WallChampion]]]:
        """怎么分组：标题和组里的英雄。"""
        out, hi = [], 1.01
        for lo, text in self.BANDS:
            out.append((text, [c for c in self.champions if lo <= c.win_rate < hi]))
            hi = lo
        return out

    def icon_url(self, champ: WallChampion) -> str:
        return champion_icon_url(champ.id)

    def tip(self, champ: WallChampion) -> str:
        return f"{champ.name}  {champ.title}\n胜率 {champ.win_rate:.1%}，{games_text(champ.games)}"

    def ring(self, _champ: WallChampion) -> QColor | None:
        """平时的边框颜色。"""
        return None

    def paint_over(self, p: QPainter, champ: WallChampion, center: QPointF) -> None:
        """画在头像上面的东西，例如名字。"""

    def _layout_cells(self) -> None:
        rg = self.R + self.GAP / 2 + 0.6
        dx, dy = math.sqrt(3) * rg, 1.5 * rg
        avail = max(dx * 3, self.width() - self.LABEL_W)
        even = max(2, int(avail // dx))
        odd = max(1, int((avail - dx / 2) // dx))
        self._cells, self._labels = [], []
        y = rg
        for text, group in self.groups():
            if not group:
                continue
            self._labels.append((y, text, len(group)))
            i = row = 0
            while i < len(group):
                n = even if row % 2 == 0 else odd
                x0 = self.LABEL_W + dx / 2 + (0 if row % 2 == 0 else dx / 2)
                for k, champ in enumerate(group[i:i + n]):
                    self._cells.append(_Cell(champ, QPointF(x0 + k * dx, y + row * dy)))
                i += n
                row += 1
            y += (row - 1) * dy + 2 * rg + self.GROUP_GAP
        self.setFixedHeight(int(max(1, y - rg - self.GROUP_GAP + 6)))
        self.update()

    def resizeEvent(self, event) -> None:  # noqa: N802
        if event.size().width() != event.oldSize().width():
            self._layout_cells()

    def _cell_rect(self, i: int) -> QRect:
        c, m = self._cells[i].center, self.R + 6
        return QRectF(c.x() - m, c.y() - m, 2 * m, 2 * m).toAlignedRect()

    def _hit(self, pos: QPointF) -> int:
        for i, cell in enumerate(self._cells):
            if abs(cell.center.x() - pos.x()) < self.R and abs(cell.center.y() - pos.y()) < self.R:
                if hex_path(cell.center, self.R + 1).contains(pos):
                    return i
        return -1

    def _on_icon(self, url: str) -> None:
        if any(self.icon_url(c) == url for c in self.champions):
            self.update()

    # ------------------------------------------------------------------ 交互
    def _set_hover(self, i: int) -> None:
        if i == self._hover:
            return
        for k in (self._hover, i):
            if 0 <= k < len(self._cells):
                self.update(self._cell_rect(k))
        self._hover = i
        self.setCursor(Qt.PointingHandCursor if i >= 0 else Qt.ArrowCursor)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        i = self._hit(event.position())
        self._set_hover(i)
        if i >= 0:
            c = self._cells[i].champ
            QToolTip.showText(event.globalPosition().toPoint(), self.tip(c), self, self._cell_rect(i))

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._set_hover(-1)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        i = self._hit(event.position())
        if event.button() == Qt.LeftButton and i >= 0:
            self._focus = i
            self.clicked.emit(self._cells[i].champ.id)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if not self._cells:
            return super().keyPressEvent(event)
        i = max(0, self._focus)
        key = event.key()
        if key in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit(self._cells[i].champ.id)
            return
        if key in (Qt.Key_Left, Qt.Key_Right):
            i = min(len(self._cells) - 1, max(0, i + (1 if key == Qt.Key_Right else -1)))
        elif key in (Qt.Key_Up, Qt.Key_Down):
            here = self._cells[i].center
            down = key == Qt.Key_Down
            rows = sorted({round(c.center.y(), 1) for c in self._cells}, reverse=not down)
            target = next((y for y in rows if (y > here.y() + 1 if down else y < here.y() - 1)), None)
            if target is not None:
                i = min((k for k, c in enumerate(self._cells) if abs(c.center.y() - target) < 1),
                        key=lambda k: abs(self._cells[k].center.x() - here.x()))
        else:
            return super().keyPressEvent(event)
        self._focus = i
        area = self.parentWidget()
        while area is not None and not isinstance(area, QScrollArea):
            area = area.parentWidget()
        if area is not None:  # 用方向键移到屏幕外的英雄时跟着滚动
            c = self.mapTo(area.widget(), self._cells[i].center.toPoint())
            area.ensureVisible(c.x(), c.y(), 0, int(self.R * 2))
        self.update()

    def focusInEvent(self, event) -> None:  # noqa: N802
        if self._focus < 0 and event.reason() in (Qt.TabFocusReason, Qt.BacktabFocusReason):
            self._focus = 0
        self.update()

    def focusOutEvent(self, event) -> None:  # noqa: N802
        self.update()

    # ------------------------------------------------------------------ 绘制
    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        for y, text, n in self._labels:
            p.setFont(t.font("num", 15, QFont.DemiBold))
            p.setPen(t.color("chalk"))
            p.drawText(QRectF(0, y - 20, self.LABEL_W - 8, 22), Qt.AlignLeft | Qt.AlignVCenter, text)
            p.setFont(t.font("ui", 12))
            p.setPen(t.color("dim"))
            p.drawText(QRectF(0, y + 2, self.LABEL_W - 8, 20), Qt.AlignLeft | Qt.AlignVCenter, f"{n} 个{self.NOUN}")
        for i, cell in enumerate(self._cells):
            if not event.rect().intersects(self._cell_rect(i)):
                continue
            c = cell.champ
            ring = self.ring(c)
            if i == self._hover or c.id == self.selected or (self.hasFocus() and i == self._focus):
                ring = t.color("accent")
            elif self.query and self.matches(c):
                ring = t.color("brass")
            alpha = 1.0 if self.matches(c) else 0.18
            paint_hex_icon(p, t, self.icons, self.icon_url(c), cell.center, self.R, c.name, ring, 2.2, alpha=alpha, zoom=1.1)
            p.setOpacity(alpha)
            self.paint_over(p, c, cell.center)
            p.setOpacity(1.0)
        p.end()
