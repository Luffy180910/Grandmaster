"""头像墙：大乱斗首页的英雄，云顶的弈子也用它排（见 ``tft/units.py``）。"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QScrollArea, QSizePolicy, QToolTip, QWidget

from grandmaster.data.icon_urls import champion_icon_url
from grandmaster.ui.icons import IconCache
from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.motion import DIM
from grandmaster.ui.theme.shapes import fill, paint_focus
from grandmaster.ui.widgets.icons import paint_icon
from grandmaster.ui.wording import games_text, search_key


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
    box: QRectF  # 头像的位置


class Wall(QWidget):
    """全部英雄的头像，按胜率从高到低分组，一组一条细线。点一个英雄就切到他。"""

    clicked = Signal(int)
    SIZE = 52
    GAP = 5
    NAME_H = 0  # 头像下面写名字的地方
    LABEL_W = 104
    PAD = 16  # 一组的内容和细线隔开多少
    NOUN = "英雄"
    BANDS = ((0.55, "55% 以上"), (0.53, "53–55%"), (0.51, "51–53%"), (0.49, "49–51%"), (0.47, "47–49%"), (0.0, "47% 以下"))

    def __init__(self, theme: Theme, icons: IconCache | None) -> None:
        super().__init__()
        self.theme, self.icons = theme, icons
        self.champions: list[WallChampion] = []
        self.query = ""
        self.selected: int | None = None
        self._cells: list[_Cell] = []
        self._labels: list[tuple[float, str, int]] = []  # 每一组从哪里开始、叫什么、几个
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

    def paint_under(self, p: QPainter, champ: WallChampion, box: QRectF) -> None:
        """画在头像下面的东西，例如名字。"""

    def _layout_cells(self) -> None:
        dx, dy = self.SIZE + self.GAP, self.SIZE + self.NAME_H + self.GAP
        columns = max(3, int((self.width() - self.LABEL_W + self.GAP) // dx))
        self._cells, self._labels = [], []
        y = 0.0
        for text, group in self.groups():
            if not group:
                continue
            self._labels.append((y, text, len(group)))
            top = y + 1 + self.PAD
            for i, champ in enumerate(group):
                row, col = divmod(i, columns)
                self._cells.append(_Cell(champ, QRectF(self.LABEL_W + col * dx, top + row * dy, self.SIZE, self.SIZE)))
            y = top + ((len(group) - 1) // columns + 1) * dy - self.GAP + self.PAD
        self.setFixedHeight(int(max(1, y)))
        self.update()

    def resizeEvent(self, event) -> None:  # noqa: N802
        if event.size().width() != event.oldSize().width():
            self._layout_cells()

    def _cell_rect(self, i: int) -> QRect:
        return self._cells[i].box.adjusted(-5, -5, 5, 5 + self.NAME_H).toAlignedRect()

    def _hit(self, pos: QPointF) -> int:
        return next((i for i, cell in enumerate(self._cells) if cell.box.adjusted(0, 0, 0, self.NAME_H).contains(pos)), -1)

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
            i = self._above_or_below(i, key == Qt.Key_Down)
        else:
            return super().keyPressEvent(event)
        self._focus = i
        area = self.parentWidget()
        while area is not None and not isinstance(area, QScrollArea):
            area = area.parentWidget()
        if area is not None:  # 用方向键移到屏幕外的英雄时跟着滚动
            c = self.mapTo(area.widget(), self._cells[i].box.center().toPoint())
            area.ensureVisible(c.x(), c.y(), 0, self.SIZE)
        self.update()

    def _above_or_below(self, i: int, down: bool) -> int:
        """上一排或下一排里离得最近的那个；没有就不动。"""
        here = self._cells[i].box
        rows = sorted({c.box.y() for c in self._cells}, reverse=not down)
        target = next((y for y in rows if (y > here.y() if down else y < here.y())), None)
        if target is None:
            return i
        return min((k for k, c in enumerate(self._cells) if c.box.y() == target),
                   key=lambda k: abs(self._cells[k].box.x() - here.x()))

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
        for y, text, n in self._labels:
            fill(p, 0, y, self.width(), 1, t.color("line-soft"))
            p.setFont(t.font("data"))
            p.setPen(t.color("ink"))
            p.drawText(QRectF(0, y + self.PAD, self.LABEL_W - 8, 20), Qt.AlignLeft | Qt.AlignVCenter, text)
            p.setFont(t.font("small"))
            p.setPen(t.color("fig-cap-ink"))
            p.drawText(QRectF(0, y + self.PAD + 22, self.LABEL_W - 8, 18), Qt.AlignLeft | Qt.AlignVCenter, f"{n} 个{self.NOUN}")
        for i, cell in enumerate(self._cells):
            if not event.rect().intersects(self._cell_rect(i)):
                continue
            c, box, found = cell.champ, cell.box, self.matches(cell.champ)
            p.setOpacity(1.0 if found else DIM)
            paint_icon(p, t, self.icons, self.icon_url(c), box, c.name)
            self.paint_under(p, c, box)
            p.setOpacity(1.0)
            if i == self._hover or c.id == self.selected or (self.hasFocus() and i == self._focus) or (self.query and found):
                paint_focus(p, t, box)
        p.end()
