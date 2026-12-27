"""「数据」页的表格：可以点着排序的列名，和一局一行的数字。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QFontMetrics, QPainter
from PySide6.QtWidgets import QPushButton, QSizePolicy, QWidget

from grandmaster.engine.tft.table import Chosen, Row, queue_name
from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.shapes import fill, paint_arrow, paint_row_focus
from grandmaster.ui.widgets.basic import paint_text
from grandmaster.ui.widgets.tft.table import Column, Columns

NONE = "–"  # 没记到的


# ---------------------------------------------------------------------- 有哪些列
@dataclass(frozen=True)
class Field:
    sort: str  # 按什么排，engine/tft/table.py 的 SORTS 里的编号；空的不能排
    column: Column
    text: Callable[[Row], str]
    hint: str = ""  # 鼠标指着列名时，说清楚这一列是什么
    down: bool = True  # 第一次点时从大到小
    pad: int = 0  # 靠左的一列，和左边那一列隔开多少


def _num(value: int | None) -> str:
    return NONE if value is None else str(value)


FIELDS = (
    Field("time", Column("时间", 126, "text"), lambda r: r.when, "什么时候打完的"),
    Field("queue", Column("模式", 66, "text", optional=True), lambda r: queue_name(r.game.queue), down=False, pad=10),
    Field("place", Column("名次", 40, "lead"), lambda r: str(r.game.place), down=False),
    Field("level", Column("等级", 40), lambda r: _num(r.level), "打完时几级"),
    Field("comp", Column("阵容", 204, "text"), lambda r: r.comp or r.leads or NONE,
          "和「阵容」页里哪一套最像。颜色浅的没对上哪一套，写的是装备最多的弈子", down=False, pad=20),
    Field("", Column("海克斯", 0, "text"), lambda r: "、".join(c.picked for c in r.chosen if c.picked) or NONE,
          "局中读屏记下来的，选了哪张是猜的，在「对局」页可以改", pad=16),
    Field("damage", Column("伤害", 46), lambda r: _num(r.details.damage), "对别的玩家一共造成多少伤害"),
    Field("eliminated", Column("淘汰", 42, optional=True), lambda r: _num(r.details.eliminated), "亲手淘汰了几个人"),
    Field("gold", Column("剩金币", 52, optional=True), lambda r: _num(r.details.gold), "出局或者赢下来时还剩多少金币"),
    Field("round", Column("打到", 46), lambda r: r.last_stage or NONE, "打到第几回合"),
)
COMP, AUGMENTS, ROUND = (next(i for i, f in enumerate(FIELDS) if f.column.caption == name) for name in ("阵容", "海克斯", "打到"))
DATA_COLUMNS = Columns(tuple(f.column for f in FIELDS), narrow=860)


def cells(width: float, height: float) -> list[tuple[int, QRectF]]:
    """(第几列, 文字放在哪)。列名和每一行都用它，上下才对得齐。"""
    return [(i, QRectF(r.x() + FIELDS[i].pad, 0, r.width() - FIELDS[i].pad, height)) for i, r in DATA_COLUMNS.place(width)]


# ---------------------------------------------------------------------- 列名
class HeadButton(QPushButton):
    """一个列名，点一下按它排。正在按它排的墨色更深，旁边有箭头：朝下是从大到小。"""

    ARROW = 12

    def __init__(self, theme: Theme, field: Field) -> None:
        super().__init__(field.column.caption)
        self.theme, self.field = theme, field
        self.order: bool | None = None  # True 从大到小，False 从小到大，None 没有按它排
        self.setToolTip(field.hint)
        self.setEnabled(bool(field.sort))
        if field.sort:
            self.setCursor(Qt.PointingHandCursor)
            self.setFocusPolicy(Qt.TabFocus)
        self.set_order(None)

    def set_order(self, order: bool | None) -> None:
        self.order = order
        name = self.field.column.caption
        now = "" if order is None else "，正在从大到小排" if order else "，正在从小到大排"
        self.setAccessibleName(f"按{name}排序{now}" if self.field.sort else name)
        self.update()

    def _text_width(self) -> int:
        return QFontMetrics(self.theme.font("fig-meta")).horizontalAdvance(self.text())

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._text_width() + (self.ARROW if self.field.sort else 0), SortHeader.H)

    def paintEvent(self, event) -> None:  # noqa: N802
        t, w, h = self.theme, self._text_width(), self.height()
        left = self.field.column.kind == "text"
        x = 0 if left else self.width() - w  # 数字的列靠右，箭头放在左边，列名才和下面的数字对齐
        color = "ink" if self.order is not None else "ink-2" if self.isEnabled() and self.underMouse() else "fig-cap-ink"
        p = QPainter(self)
        paint_text(p, t, QRectF(x, 0, w + 1, h), self.text(), "fig-meta", color)
        if self.order is not None:
            paint_arrow(p, QPointF(w + 8 if left else x - 8, h / 2), "down" if self.order else "up", t.color("ink"))
        if self.hasFocus():  # 上下两条线，和行的一样：列名紧贴两边，外面没有地方画框
            for y in (7, h - 8):
                fill(p, x, y, w, 1, t.color("ink"))
        p.end()


class SortHeader(QWidget):
    """表格最上面的一行列名。"""

    changed = Signal()
    H = 34

    def __init__(self, theme: Theme) -> None:
        super().__init__()
        self.key, self.descending = "time", True  # 新的在前
        self.setFixedHeight(self.H)
        self.buttons = [HeadButton(theme, f) for f in FIELDS]
        for b in self.buttons:
            b.setParent(self)
            b.clicked.connect(lambda _=False, b=b: self._sort_by(b.field))
        self._mark()

    def _sort_by(self, field: Field) -> None:
        """换一列时用那一列最常看的方向：伤害从大到小，名次从第一名开始。再点一次反过来。"""
        self.descending = not self.descending if field.sort == self.key else field.down
        self.key = field.sort
        self._mark()
        self.changed.emit()

    def _mark(self) -> None:
        for b in self.buttons:
            b.set_order(self.descending if b.field.sort == self.key else None)

    def resizeEvent(self, event) -> None:  # noqa: N802
        shown = dict(cells(self.width(), self.H))
        for i, b in enumerate(self.buttons):
            b.setVisible(i in shown)
            if i in shown:
                b.setGeometry(shown[i].toRect())


# ---------------------------------------------------------------------- 一局
def chosen_text(c: Chosen) -> str:
    """「3-2：珠光莲花（猜的）」，下一行是给过的全部。"""
    picked = c.picked + ("（猜的）" if c.guessed else "") if c.picked else "没记到选了哪张"
    return f"{c.stage or '没读出回合'}：{picked}\n    给过：{'、'.join(c.given) or '都没认出来'}"


def board_text(r: Row) -> str:
    """打的哪套阵容、激活的羁绊、最后的盘面。"""
    head = [r.comp, "羁绊：" + "、".join(r.traits) if r.traits else ""]
    return "\n".join([*filter(None, head), *(f"{p.name} {p.star} 星" + (f"：{'、'.join(p.items)}" if p.items else "") for p in r.board)])


class DataRow(QWidget):
    """一局。点一下去「对局」页看这一局。"""

    clicked = Signal()
    H = 38
    level = 1.0  # 旁边的行被指着时退后，见 widgets/tft/fade.py

    def __init__(self, theme: Theme, row: Row) -> None:
        super().__init__()
        self.theme, self.row = theme, row
        self.texts = [f.text(row) for f in FIELDS]
        self.setFixedHeight(self.H)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setMouseTracking(True)
        self.setAccessibleName("，".join(f"{f.column.caption} {text}" for f, text in zip(FIELDS, self.texts) if text != NONE))

    # ------------------------------------------------------------------ 交互
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.clicked.emit()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self.setToolTip(self.tip(next((i for i, r in cells(self.width(), self.H) if r.contains(event.position())), -1)))

    def tip(self, column: int) -> str:
        """放不下的、表里没有列的，鼠标指着时写出来。"""
        if column == COMP:
            return board_text(self.row)
        if column == AUGMENTS:
            return "\n".join(chosen_text(c) for c in self.row.chosen)
        alive = self.row.details.alive
        return f"活了 {alive / 60:.0f} 分钟" if column == ROUND and alive is not None else ""

    # ------------------------------------------------------------------ 绘制
    def style(self, i: int) -> tuple[str, int | None]:
        """第 i 列用什么字。"""
        kind = FIELDS[i].column.kind
        return ("fig-meta", None) if i == 0 else ("data", 15) if kind == "lead" else ("data", 13) if kind == "num" else ("note", None)

    def _color(self, i: int) -> str:
        kind, text = FIELDS[i].column.kind, self.texts[i]
        if text == NONE or i == COMP and not self.row.comp:
            return "fig-cap-ink"
        if kind == "lead":  # 前四名写得深，后四名退一步
            return "ink" if self.row.game.place <= 4 else "fig-cap-ink"
        return "ink" if i == COMP else "ink-2"

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setOpacity(self.level)
        for i, box in cells(self.width(), self.H):
            style, px = self.style(i)
            paint_text(p, self.theme, box, self.texts[i], style, self._color(i), px, right=FIELDS[i].column.kind != "text")
        if self.hasFocus():
            paint_row_focus(p, self.theme, self.width(), self.H)
        p.end()
