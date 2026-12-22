"""自绘控件：六边形头像和蜂窝墙、侧栏导航、结论、海克斯卡片和排行、胜率对比、出装。"""

from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from hexaram.engine import CardAdvice, ChampionOption
from hexaram.engine.items import BuildRoute
from hexaram.ui.icons import IconCache, champion_icon_url
from hexaram.ui.theme import Theme, avatar_pixmap, fill_with_pixmap, hex_path, paint_facets


def label(text: str = "", role: str | None = None, wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    lb.setIndent(0)  # 样式表里的 QLabel 默认会缩进几个像素，和下面的内容对不齐
    if role:
        lb.setProperty("role", role)
    lb.setWordWrap(wrap)
    return lb


def rule() -> QFrame:
    f = QFrame()
    f.setObjectName("rule")
    return f


def games_text(n: int) -> str:
    return f"{n / 10000:.1f} 万局" if n >= 10000 else f"{n} 局"


def reroll_text(advice, bold: bool = False) -> str:
    """掷骰子的期望，写成一句人话。换得回来和换不回来差不多时只说一个数。"""
    gain, mean = (f"{v:+.1f}%" for v in (advice.reroll_gain_pp, advice.reroll_mean_pp))
    if bold:
        gain, mean = f"<b>{gain}</b>", f"<b>{mean}</b>"
    text = f"掷一次骰子，胜率平均变化 {gain}。新英雄更差时，可以从替补席把旧英雄换回来"
    if abs(advice.reroll_gain_pp - advice.reroll_mean_pp) < 0.15:
        return text + "。"
    return text + f"；要是旧英雄被别人拿走，平均是 {mean}。"


def band_text(gap) -> str:
    """分段对比的短句：高分段和娱乐局谁用得更好、差多少。"""
    return f"{'高分段' if gap.favors_high else '娱乐局'}用得更好（差 {abs(gap.gap_pp):.1f}%）"


# ====================================================================== 六边形图标
def paint_hex_icon(p: QPainter, theme: Theme, icons: IconCache | None, url: str, center: QPointF, r: float,
                   text: str, ring: QColor | None = None, ring_w: float = 2.0, alpha: float = 1.0,
                   zoom: float = 1.0, fill: QColor | None = None) -> None:
    """六边形里的头像或图标；图还没下载好时写名字的第一个字。"""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setOpacity(p.opacity() * alpha)
    path = hex_path(center, r)
    dpr = p.device().devicePixelRatioF() if p.device() else 1.0
    pm = icons.scaled(url, int(math.ceil(2 * r * zoom * dpr))) if (icons and url) else None
    if fill is not None or pm is None:
        p.fillPath(path, fill if fill is not None else theme.color("panel"))
    if pm is not None:
        fill_with_pixmap(p, path, pm, zoom)
    else:
        p.setFont(theme.font("kai", max(10, int(r * 0.82))))
        p.setPen(theme.color("fog") if fill is None else QColor("#B9C7D2"))
        p.drawText(QRectF(center.x() - r, center.y() - r, 2 * r, 2 * r), Qt.AlignCenter, (text or "?")[:1])
    if ring is not None:
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(ring, ring_w))
        p.drawPath(hex_path(center, r + ring_w * 0.5 + 1))
    p.restore()


def paint_item_icon(p: QPainter, theme: Theme, icons: IconCache | None, box: QRectF, name: str, icon: str,
                    owned: bool, radius: float = 7) -> None:
    """画一个装备图标；没有图标时用装备名的第一个字代替。已做出的描一圈绿色。"""
    clip = QPainterPath()
    clip.addRoundedRect(box, radius, radius)
    dpr = p.device().devicePixelRatioF() if p.device() else 1.0
    pm = icons.scaled(icon, int(math.ceil(box.width() * 1.06 * dpr))) if icons and icon else None
    if pm is not None:
        fill_with_pixmap(p, clip, pm, 1.06)
    else:
        p.fillPath(clip, theme.color("panel"))
        p.setFont(theme.font("kai", max(10, int(box.height() * 0.42))))
        p.setPen(theme.color("fog"))
        p.drawText(box, Qt.AlignCenter, name[:1])
    if owned:
        p.setPen(QPen(theme.color("up"), 2.4))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(box.adjusted(1.2, 1.2, -1.2, -1.2), radius - 1, radius - 1)


class HexAvatar(QWidget):
    """用户自己的头像。"""

    def __init__(self, theme: Theme, size: int = 72) -> None:
        super().__init__()
        self.theme = theme
        self._size = size
        self.nickname = ""
        self.image_path = ""
        self.setFixedSize(size, size)

    def set_profile(self, nickname: str, image_path: str = "") -> None:
        self.nickname, self.image_path = nickname, image_path
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        dpr = self.devicePixelRatioF()
        p.drawPixmap(0, 0, avatar_pixmap(self.theme, self._size, self.nickname, self.image_path, dpr))
        p.end()


class HexIcon(QWidget):
    """一个英雄或海克斯的六边形图标。"""

    def __init__(self, theme: Theme, icons: IconCache | None, size: int, zoom: float = 1.12) -> None:
        super().__init__()
        self.theme, self.icons, self.zoom = theme, icons, zoom
        self.url = self.text = ""
        self.ring: str | None = None  # 主题颜色名，或 "rarity:gold" 这样的稀有度
        self.empty = True
        self.setFixedSize(size, size)
        if icons is not None:
            icons.loaded.connect(lambda url: url == self.url and self.update())

    def set_icon(self, url: str, text: str, ring: str | None = None) -> None:
        self.url, self.text, self.ring, self.empty = url, text, ring, False
        self.update()

    def clear(self) -> None:
        self.url = self.text = ""
        self.empty = True
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(self.width() / 2, self.height() / 2)
        r = self.width() / 2 - 4
        if self.empty:
            p.setPen(QPen(t.color("line"), 1.5))
            p.drawPath(hex_path(c, r))
            paint_facets(p, c, r, t.color("dim"), 80)
        else:
            ring = None
            fill = None
            if self.ring and self.ring.startswith("rarity:"):
                ring = t.rarity_color(self.ring.split(":", 1)[1])
                fill = QColor(t.hud().color("deck"))  # 海克斯图标是浅色线条，两种模式都放在深色底上
            elif self.ring:
                ring = t.color(self.ring)
            paint_hex_icon(p, t, self.icons, self.url, c, r, self.text, ring, 2.0, zoom=self.zoom, fill=fill)
        p.end()


# ====================================================================== 侧栏
class NavButton(QAbstractButton):
    """侧栏的一项：选中时左边出现一个实心六边形，不用色块。"""

    H = 42

    def __init__(self, theme: Theme, text: str) -> None:
        super().__init__()
        self.theme = theme
        self.setText(text)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(self.H)
        self.setFocusPolicy(Qt.StrongFocus)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(180, self.H)

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        h = self.height()
        active = self.isChecked()
        c = QPointF(30, h / 2)
        if active:
            p.fillPath(hex_path(c, 6), t.color("accent"))
        elif self.underMouse() or self.hasFocus():
            p.setPen(QPen(t.color("accent") if self.hasFocus() else t.color("dim"), 1.4))
            p.drawPath(hex_path(c, 5.5))
        p.setFont(t.font("ui", 15, QFont.DemiBold if active else QFont.Normal))
        p.setPen(t.color("chalk") if active or self.underMouse() else t.color("fog"))
        p.drawText(QRectF(48, 0, self.width() - 54, h), Qt.AlignVCenter | Qt.AlignLeft, self.text())
        p.end()

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()


class ElidedLabel(QLabel):
    """放不下时末尾显示省略号；text() 仍然是全文，悬停可以看完整内容。"""

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setFont(self.font())
        p.setPen(self.palette().color(self.foregroundRole()))
        p.drawText(self.rect(), Qt.AlignVCenter | Qt.AlignLeft,
                   QFontMetrics(self.font()).elidedText(self.text(), Qt.ElideRight, self.width()))
        p.end()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(20, super().minimumSizeHint().height())


class StatusRow(QWidget):
    COLORS = {"ok": "up", "warn": "brass", "error": "down", "off": "dim"}

    def __init__(self, theme: Theme, title: str) -> None:
        super().__init__()
        self.theme = theme
        self.state = "off"
        self.name = title
        self.setFixedHeight(22)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(42, 0, 14, 0)
        lay.setSpacing(0)
        self.text = ElidedLabel(title)
        self.text.setProperty("role", "faint")
        lay.addWidget(self.text, 1)

    def set_status(self, text: str, state: str, detail: str = "") -> None:
        self.state = state
        self.text.setText(text)
        self.setToolTip(f"{self.name}：{detail or text}")
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(self.theme.color(self.COLORS.get(self.state, "dim")))
        p.drawEllipse(QPointF(30, self.height() / 2), 3, 3)
        p.end()


class ModeButton(QAbstractButton):
    """深色 / 浅色切换：画的是切换之后的样子（深色时画太阳）。"""

    def __init__(self, theme: Theme) -> None:
        super().__init__()
        self.theme = theme
        self.setFixedSize(30, 30)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("切换深色或浅色")

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        self.setToolTip("换成浅色" if t.mode == "dark" else "换成深色")
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        color = t.color("accent") if self.underMouse() or self.hasFocus() else t.color("dim")
        c = QPointF(15, 15)
        if t.mode == "dark":
            p.setPen(QPen(color, 1.6, Qt.SolidLine, Qt.RoundCap))
            p.drawEllipse(c, 4.2, 4.2)
            for i in range(8):
                a = math.radians(45 * i)
                p.drawLine(QPointF(c.x() + 7 * math.cos(a), c.y() + 7 * math.sin(a)),
                           QPointF(c.x() + 9 * math.cos(a), c.y() + 9 * math.sin(a)))
        else:
            moon = QPainterPath()
            moon.addEllipse(c, 7.5, 7.5)
            cut = QPainterPath()
            cut.addEllipse(QPointF(c.x() + 4, c.y() - 3), 6.4, 6.4)
            p.fillPath(moon.subtracted(cut), color)
        p.end()

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()


# ====================================================================== 结论
class Verdict(QWidget):
    """每页最上面的一句话结论（文楷），下面一行补充说明。"""

    def __init__(self, theme: Theme, placeholder: str) -> None:
        super().__init__()
        self.theme = theme
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.quiet = True
        self.main = label(placeholder, wrap=True)
        self.sub = label("", "muted", wrap=True)
        self.sub.hide()
        lay.addWidget(self.main)
        lay.addWidget(self.sub)
        self.set_placeholder(placeholder)

    def set_placeholder(self, text: str) -> None:
        self.quiet = True
        self.main.setText(text)
        self.sub.hide()
        self.recolor()

    def set_text(self, main: str, sub: str = "") -> None:
        self.quiet = False
        self.main.setText(main)
        self.sub.setText(sub)
        self.sub.setVisible(bool(sub))
        self.recolor()

    def recolor(self) -> None:
        """字体和颜色都写在控件自己的样式里：用 setFont 的话，换主题重新应用样式表时会被还原。"""
        t = self.theme
        self.main.setStyleSheet(
            f'font-family: "{t.fonts.kai}"; font-size: {20 if self.quiet else 27}px; '
            f'color: {t.color("fog" if self.quiet else "chalk").name()};')

    def text(self) -> str:
        return self.main.text()


# ====================================================================== 蜂窝墙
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
        self.query = text.strip()
        self.update()

    def set_selected(self, champion_id: int | None) -> None:
        self.selected = champion_id
        self.update()

    def matches(self, champ: WallChampion) -> bool:
        return not self.query or self.query in champ.name or self.query in champ.title

    def first_match(self) -> WallChampion | None:
        return next((c for c in self.champions if self.matches(c)), None) if self.query else None

    # ------------------------------------------------------------------ 排版
    def _layout_cells(self) -> None:
        rg = self.R + self.GAP / 2 + 0.6
        dx, dy = math.sqrt(3) * rg, 1.5 * rg
        avail = max(dx * 3, self.width() - self.LABEL_W)
        even = max(2, int(avail // dx))
        odd = max(1, int((avail - dx / 2) // dx))
        self._cells, self._labels = [], []
        y = rg
        hi = 1.01
        for lo, text in self.BANDS:
            group = [c for c in self.champions if lo <= c.win_rate < hi]
            hi = lo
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
        if "champion-icons" in url:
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
            QToolTip.showText(event.globalPosition().toPoint(),
                              f"{c.name}  {c.title}\n胜率 {c.win_rate:.1%}，{games_text(c.games)}", self, self._cell_rect(i))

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
            p.drawText(QRectF(0, y + 2, self.LABEL_W - 8, 20), Qt.AlignLeft | Qt.AlignVCenter, f"{n} 个英雄")
        for i, cell in enumerate(self._cells):
            if not event.rect().intersects(self._cell_rect(i)):
                continue
            c = cell.champ
            ring = None
            if i == self._hover or c.id == self.selected or (self.hasFocus() and i == self._focus):
                ring = t.color("accent")
            elif self.query and self.matches(c):
                ring = t.color("brass")
            paint_hex_icon(p, t, self.icons, champion_icon_url(c.id), cell.center, self.R, c.name, ring, 2.2,
                           alpha=1.0 if self.matches(c) else 0.18, zoom=1.1)
        p.end()


# ====================================================================== 当前英雄
class ChampionHeader(QWidget):
    """海克斯页和出装页顶部：现在看的是哪个英雄。"""

    def __init__(self, theme: Theme, icons: IconCache | None) -> None:
        super().__init__()
        self.theme = theme
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        self.portrait = HexIcon(theme, icons, 72)
        lay.addWidget(self.portrait)
        text = QVBoxLayout()
        text.setSpacing(3)
        self.name = label("还没有选择英雄")
        self.name.setFont(theme.font("kai", 26))
        self.meta = label("在右边搜索，或者在「英雄」页点一个头像", "muted", wrap=True)
        self.meta.setMinimumWidth(190)
        text.addStretch(1)
        text.addWidget(self.name)
        text.addWidget(self.meta)
        text.addStretch(1)
        lay.addLayout(text, 1)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(8)
        lay.addLayout(self.actions)

    def set_champion(self, champ) -> None:
        if champ is None:
            self.portrait.clear()
            self.name.setText("还没有选择英雄")
            self.meta.setText("在右边搜索，或者在「英雄」页点一个头像")
            return
        self.portrait.set_icon(champion_icon_url(champ.id), champ.name)
        self.name.setText(champ.name)
        wr = f"胜率 {champ.win_rate:.1%}，{games_text(champ.games)}" if champ.games else "暂时没有对局"
        self.meta.setText(f"{champ.title}，{wr}" if champ.title else wr)


# ====================================================================== 海克斯卡片
class AugmentCardView(QFrame):
    ownedClicked = Signal(int)

    def __init__(self, theme: Theme, icons: IconCache | None = None) -> None:
        super().__init__()
        self.theme, self.icons = theme, icons
        self.setObjectName("card")
        self.augment_id: int | None = None
        self.card: CardAdvice | None = None
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 12)
        lay.setSpacing(4)

        top = QHBoxLayout()
        top.setSpacing(9)
        self.icon = HexIcon(theme, icons, 56, zoom=0.86)
        names = QVBoxLayout()
        names.setSpacing(2)
        self.name = label(wrap=True)
        self.name.setFont(theme.font("ui", 16, QFont.DemiBold))
        self.rarity = label("", "faint")
        names.addStretch(1)
        names.addWidget(self.name)
        names.addWidget(self.rarity)
        names.addStretch(1)
        self.tier = label()
        self.tier.setFont(theme.font("num", 30, QFont.DemiBold))
        top.addWidget(self.icon, 0, Qt.AlignTop)
        top.addLayout(names, 1)
        top.addWidget(self.tier, 0, Qt.AlignTop)
        lay.addLayout(top)
        lay.addSpacing(12)

        self.delta = label()
        self.delta.setFont(theme.font("num", 34, QFont.DemiBold))
        self.stats = label("", "muted")
        lay.addWidget(self.delta)
        lay.addWidget(self.stats)
        lay.addSpacing(8)

        self.advice = label(wrap=True)
        self.advice.setFont(theme.font("ui", 14, QFont.DemiBold))
        self.band = label("", "faint", wrap=True)  # 前 5% 和娱乐局差得明显时才显示
        self.band.hide()
        self.note = label("", "faint", wrap=True)  # 数据口径有偏差时的提醒
        self.note.hide()
        lay.addWidget(self.advice)
        lay.addWidget(self.band)
        lay.addWidget(self.note)
        lay.addStretch(1)
        lay.addSpacing(6)

        self.btn_owned = QPushButton("我选了这张")
        self.btn_owned.setProperty("kind", "link")
        self.btn_owned.setCursor(Qt.PointingHandCursor)
        self.btn_owned.clicked.connect(lambda: self.augment_id is not None and self.ownedClicked.emit(self.augment_id))
        lay.addWidget(self.btn_owned, 0, Qt.AlignLeft)

    def set_card(self, card: CardAdvice, band_gap=None) -> None:
        s = card.score
        self.card = card
        self.augment_id = s.augment.id
        self.icon.set_icon(self.icons.augment_url(s.augment.id) if self.icons else "", s.augment.name,
                           f"rarity:{s.augment.rarity}")
        self.name.setText(s.augment.name)
        rank = f"，本英雄第 {s.rank}/{s.rank_total}" if s.rank else ""
        self.rarity.setText(f"{s.augment.rarity_label}{rank}")
        self.tier.setText(s.tier)
        self.delta.setText(f"{s.delta_pp:+.1f}%")
        self.stats.setText(f"拿了之后胜率 {s.win_rate:.1%}，{games_text(s.games)}" if s.games else "本英雄还没有样本，按其他英雄估算")
        self.advice.setText(card.label)
        self.set_band_gap(band_gap)
        self.note.setText(f"注意：{s.unreliable}" if s.unreliable else "")
        self.note.setVisible(bool(s.unreliable))
        self.setToolTip("\n".join(s.reasons))
        self.setProperty("best", "true" if card.is_best else "false")
        self.recolor()

    def recolor(self) -> None:
        if self.card is None:
            return
        t, s = self.theme, self.card.score
        self.tier.setStyleSheet(f"color: {t.tier_color(s.tier).name()};")
        self.delta.setStyleSheet(f"color: {t.delta_color(s.delta_pp).name()};")
        strong = self.card.is_best or self.card.action == "reroll"
        self.advice.setStyleSheet(f"color: {t.color('brass' if strong else 'fog').name()};")
        self.style().unpolish(self)
        self.style().polish(self)

    def set_band_gap(self, gap) -> None:
        """gap 为 hexaram.engine.BandGap 或 None。"""
        if gap is None:
            self.band.hide()
            return
        self.band.setText(band_text(gap))
        self.band.setToolTip(f"{gap.text}\n{gap.detail}")
        self.band.show()


class EmptyHint(QFrame):
    """还没有三选一时：三个空的六边形，加一句话说明会发生什么。"""

    def __init__(self, theme: Theme, text: str) -> None:
        super().__init__()
        self.theme = theme
        self.setObjectName("empty")
        self.setMinimumHeight(118)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(214, 10, 24, 10)
        self.text = label(text, "muted", wrap=True)
        lay.addWidget(self.text)

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        for i, rarity in enumerate(("silver", "gold", "prismatic")):
            c = QPointF(34 + i * 60, self.height() / 2)
            color = t.rarity_color(rarity)
            color.setAlpha(150)
            p.setPen(QPen(color, 1.6))
            p.setBrush(Qt.NoBrush)
            p.drawPath(hex_path(c, 28))
            paint_facets(p, c, 28, color, 55)
        p.end()


# ====================================================================== 海克斯排行
class RankList(QWidget):
    """本英雄某个稀有度的海克斯排行。变化用以 0 为中心的横条表示，长短可以直接比。"""

    ROW_H = 40
    HEAD_H = 30

    def __init__(self, theme: Theme, icons: IconCache | None) -> None:
        super().__init__()
        self.theme, self.icons = theme, icons
        self.rows: list[tuple[object, object]] = []  # (AugmentScore, BandGap | None)
        self.total = 0
        self.setMinimumWidth(420)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(self.HEAD_H)
        if icons is not None:
            icons.loaded.connect(lambda url: "augments" in url and self.update())

    def set_rows(self, rows: list[tuple[object, object]], total: int) -> None:
        self.rows, self.total = rows, total
        self.setFixedHeight(self.HEAD_H + len(rows) * self.ROW_H)
        self.setVisible(bool(rows))
        self.update()

    def _columns(self) -> dict[str, QRectF]:
        w = self.width()
        num, tier, wr, games = 30, 34, 60, 84
        band = 96 if any(gap is not None for _, gap in self.rows) else 0
        name = max(166, min(230, w * 0.27))
        if w - 48 - num - name - tier - wr - games - band < 130:
            games = 0  # 地方不够时先省掉局数，悬停仍然能看到
        bar = max(110, w - 48 - num - name - tier - wr - games - band)
        out, x = {}, 0.0
        for key, cw in (("num", num), ("name", name), ("tier", tier), ("bar", bar), ("wr", wr), ("games", games), ("band", band)):
            if not cw:
                continue
            out[key] = QRectF(x, 0, cw, self.ROW_H)
            x += cw + (12 if key in ("tier", "bar") else 0)
        return out

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        i = int((event.position().y() - self.HEAD_H) // self.ROW_H)
        if 0 <= i < len(self.rows) and event.position().y() >= self.HEAD_H:
            s, gap = self.rows[i]
            tip = [f"胜率 {s.win_rate:.1%}，{games_text(s.games)}", *s.reasons] + ([f"注意：{s.unreliable}"] if s.unreliable else []) + ([gap.text, gap.detail] if gap else [])
            QToolTip.showText(event.globalPosition().toPoint(), "\n".join([s.augment.name, *tip]), self)

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        col = self._columns()
        p.setFont(t.font("ui", 12))
        p.setPen(t.color("dim"))
        for key, text, align in (("name", "海克斯", Qt.AlignLeft), ("tier", "档位", Qt.AlignHCenter),
                                 ("bar", "拿了之后胜率变化", Qt.AlignLeft), ("wr", "胜率", Qt.AlignRight),
                                 ("games", "局数", Qt.AlignRight), ("band", "谁更会用", Qt.AlignRight)):
            if key not in col:
                continue
            r = QRectF(col[key])
            r.setHeight(self.HEAD_H - 6)
            p.drawText(r, align | Qt.AlignVCenter, text)
        p.setPen(QPen(t.color("hair"), 1))
        p.drawLine(QPointF(0, self.HEAD_H - 0.5), QPointF(self.width(), self.HEAD_H - 0.5))

        zero, per = delta_axis(col["bar"], [s.delta_pp for s, _ in self.rows])
        dark = t.hud().color("deck")
        for i, (s, gap) in enumerate(self.rows):
            y = self.HEAD_H + i * self.ROW_H
            if not event.rect().intersects(QRect(0, y, self.width(), self.ROW_H)):
                continue

            def cell(key: str, y=y) -> QRectF:
                return col[key].translated(0, y)

            cy = y + self.ROW_H / 2
            p.setFont(t.font("num", 12))
            p.setPen(t.color("dim"))
            p.drawText(cell("num"), Qt.AlignLeft | Qt.AlignVCenter, str(s.rank))
            nx = col["name"].x()
            paint_hex_icon(p, t, self.icons, self.icons.augment_url(s.augment.id) if self.icons else "",
                           QPointF(nx + 14, cy), 13, s.augment.name, t.rarity_color(s.augment.rarity), 1.3,
                           zoom=0.86, fill=dark)
            p.setFont(t.font("ui", 14))
            p.setPen(t.color("chalk"))
            nr = cell("name").adjusted(36, 0, -4, 0)
            p.drawText(nr, Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetrics(p.font()).elidedText(s.augment.name, Qt.ElideRight, int(nr.width())))
            p.setFont(t.font("num", 15, QFont.DemiBold))
            p.setPen(t.tier_color(s.tier))
            p.drawText(cell("tier"), Qt.AlignCenter, s.tier)
            paint_delta_bar(p, t, cell("bar"), s.delta_pp, zero, per)
            p.setFont(t.font("num", 13))
            p.setPen(t.color("chalk"))
            p.drawText(cell("wr"), Qt.AlignRight | Qt.AlignVCenter, f"{s.win_rate:.1%}")
            p.setFont(t.font("ui", 12))
            if "games" in col:
                p.setPen(t.color("dim"))
                p.drawText(cell("games"), Qt.AlignRight | Qt.AlignVCenter, games_text(s.games) if s.games else "无样本")
            if gap is not None and "band" in col:
                p.setPen(t.color("fog"))
                p.drawText(cell("band"), Qt.AlignRight | Qt.AlignVCenter, gap.short)
            if i < len(self.rows) - 1:
                p.setPen(QPen(t.color("hair"), 1))
                p.drawLine(QPointF(0, y + self.ROW_H - 0.5), QPointF(self.width(), y + self.ROW_H - 0.5))
        p.end()


BAR_NUM_W = 60.0  # 横条末端留给数字的宽度


def delta_axis(r: QRectF, deltas: list[float], min_span: float = 4.0) -> tuple[float, float]:
    """横条的零点位置和每个百分点的长度。全是正数时零点在最左边，不浪费一半宽度。"""
    hi = max([0.0, *deltas])
    lo = max([0.0, *(-d for d in deltas)])
    room = r.width() - (BAR_NUM_W + 8 if hi else 0) - (BAR_NUM_W + 8 if lo else 0) - 2
    per = max(4.0, room) / max(min_span, hi + lo)
    zero = r.left() + 1 + (BAR_NUM_W + 8 + lo * per if lo else 0)
    return zero, per


def paint_delta_bar(p: QPainter, t: Theme, r: QRectF, delta: float, zero: float, per: float, alpha: int = 255) -> None:
    """从零点向左右伸展的横条，数字写在条的末端外侧。"""
    cy = r.center().y()
    p.setPen(QPen(t.color("line"), 1))
    p.drawLine(QPointF(zero, cy - 9), QPointF(zero, cy + 9))
    color = t.delta_color(delta)
    color.setAlpha(alpha)
    length = abs(delta) * per
    path = QPainterPath()
    path.addRoundedRect(QRectF(zero + 1 if delta >= 0 else zero - 1 - length, cy - 4, max(1.5, length), 8), 2, 2)
    p.fillPath(path, color)
    p.setFont(t.font("num", 13, QFont.DemiBold))
    p.setPen(color)
    if delta >= 0:
        p.drawText(QRectF(zero + length + 7, r.y(), BAR_NUM_W, r.height()), Qt.AlignLeft | Qt.AlignVCenter, f"{delta:+.1f}%")
    else:
        p.drawText(QRectF(zero - length - 7 - BAR_NUM_W, r.y(), BAR_NUM_W, r.height()), Qt.AlignRight | Qt.AlignVCenter, f"{delta:+.1f}%")


# ====================================================================== 选人对比
class ChampionBars(QWidget):
    """当前英雄、替补席、队友的胜率对比：每行一个头像和一条以「当前英雄」为零点的横条。"""

    SOURCE = {"current": "你现在的英雄", "bench": "替补席", "teammate": "队友"}
    SHORT = {"current": "当前", "bench": "替补席", "teammate": "队友"}

    def __init__(self, theme: Theme, icons: IconCache | None = None, compact: bool = False) -> None:
        super().__init__()
        self.theme, self.icons, self.compact = theme, icons, compact
        self.ROW_H = 38 if compact else 60  # 紧凑模式用于叠在客户端上的悬浮面板
        self.options: list[ChampionOption] = []
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumHeight(self.ROW_H)
        if not compact:
            self.setMaximumWidth(720)
        if icons is not None:
            icons.loaded.connect(lambda _url: self.update())

    def set_options(self, options: list[ChampionOption]) -> None:
        self.options = options
        self.setFixedHeight(max(1, len(options)) * self.ROW_H)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self.options:
            return
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        r = 14 if self.compact else 22
        text_x = 2 * r + (8 if self.compact else 16)
        name_w = 118 if self.compact else 170
        wr_w = 52 if self.compact else 76
        bar_x = text_x + name_w + wr_w + (6 if self.compact else 20)
        bar_col = QRectF(bar_x, 0, max(60.0, w - bar_x), self.ROW_H)
        zero, per = delta_axis(bar_col, [o.delta_pp for o in self.options])

        for i, o in enumerate(self.options):
            y = i * self.ROW_H
            cy = y + self.ROW_H / 2
            quiet = o.source == "teammate"
            current = o.source == "current"
            color = t.color("brass") if o.recommended else t.color("fog" if quiet else "chalk")
            ring = t.color("brass") if o.recommended else (t.color("accent") if current else None)
            paint_hex_icon(p, t, self.icons, champion_icon_url(o.champion_id), QPointF(r + 3, cy), r, o.name, ring,
                           1.6 if self.compact else 2.2, alpha=0.75 if quiet else 1.0, zoom=1.1)

            source = "建议换成他" if o.recommended else self.SOURCE.get(o.source, o.source)
            name_font = t.font("ui", 13 if self.compact else 16, QFont.Normal if quiet else QFont.DemiBold)
            p.setFont(name_font)
            p.setPen(color)
            if self.compact:
                fm = QFontMetrics(name_font)
                name = fm.elidedText(o.name, Qt.ElideRight, name_w - 44)
                p.drawText(QRectF(text_x, y, name_w, self.ROW_H), Qt.AlignVCenter | Qt.AlignLeft, name)
                p.setFont(t.font("ui", 11))
                p.setPen(t.color("dim"))
                p.drawText(QRectF(text_x + fm.horizontalAdvance(name) + 6, y + 1, 50, self.ROW_H),
                           Qt.AlignVCenter | Qt.AlignLeft, self.SHORT.get(o.source, o.source))
            else:
                p.drawText(QRectF(text_x, cy - 23, name_w, 24), Qt.AlignVCenter | Qt.AlignLeft,
                           QFontMetrics(name_font).elidedText(o.name, Qt.ElideRight, name_w - 6))
                p.setFont(t.font("ui", 12))
                p.setPen(t.color("brass") if o.recommended else t.color("dim"))
                p.drawText(QRectF(text_x, cy + 1, name_w, 20), Qt.AlignVCenter | Qt.AlignLeft, source)

            p.setFont(t.font("num", 14 if self.compact else 20, QFont.DemiBold))
            p.setPen(color)
            p.drawText(QRectF(text_x + name_w, y, wr_w, self.ROW_H), Qt.AlignVCenter | Qt.AlignRight, f"{o.win_rate:.1%}")

            if not current:
                bar = bar_col.translated(0, y)
                if self.compact:
                    p.setFont(t.font("num", 13, QFont.DemiBold))
                    c = t.delta_color(o.delta_pp)
                    p.setPen(c)
                    p.drawText(bar, Qt.AlignVCenter | Qt.AlignRight, f"{o.delta_pp:+.1f}%")
                else:
                    paint_delta_bar(p, t, bar, o.delta_pp, zero, per, 170 if quiet else 255)
        p.end()


# ====================================================================== 分段按钮、开关
class Segmented(QWidget):
    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], current: str) -> None:
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, QPushButton] = {}
        for key, text in options:
            b = QPushButton(text)
            b.setProperty("kind", "seg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setChecked(key == current)
            b.clicked.connect(lambda _=False, k=key: self._pick(k))
            self.group.addButton(b)
            self.buttons[key] = b
            lay.addWidget(b)
        self.current = current

    def _pick(self, key: str) -> None:
        self.current = key
        self.changed.emit(key)

    def set_current(self, key: str) -> None:
        self.current = key
        if key in self.buttons:
            self.buttons[key].setChecked(True)


class Toggle(QCheckBox):
    """开关。行为和勾选框一样，只是画成滑动开关。"""

    def __init__(self, theme: Theme, text: str) -> None:
        super().__init__(text)
        self.theme = theme
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(28)

    def sizeHint(self) -> QSize:  # noqa: N802
        fm = QFontMetrics(self.theme.font("ui", 13))
        return QSize(46 + fm.horizontalAdvance(self.text()) + 6, 28)

    def hitButton(self, pos) -> bool:  # noqa: N802
        return self.rect().contains(pos)

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked()
        track = QRectF(1, self.height() / 2 - 9, 34, 18)
        path = QPainterPath()
        path.addRoundedRect(track, 9, 9)
        p.fillPath(path, t.color("accent") if on else t.color("line"))
        if self.hasFocus():
            p.setPen(QPen(t.color("accent"), 1.2))
            p.drawRoundedRect(track.adjusted(-1, -1, 1, 1), 10, 10)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#FFFFFF") if on or t.mode == "light" else t.color("fog"))
        p.drawEllipse(QPointF(track.right() - 9 if on else track.left() + 9, track.center().y()), 6.2, 6.2)
        p.setFont(t.font("ui", 13))
        p.setPen(t.color("chalk"))
        p.drawText(QRectF(46, 0, self.width() - 46, self.height()), Qt.AlignVCenter | Qt.AlignLeft, self.text())
        p.end()


# ====================================================================== 出装
class BuildStrip(QWidget):
    """完整六件：前三件有先后顺序，用细线连起来；后三件（鞋和补充装备）隔开一段。"""

    def __init__(self, theme: Theme, icons: IconCache | None, size: int = 44, names: bool = True,
                 captions: bool = False) -> None:
        super().__init__()
        self.theme, self.icons = theme, icons
        self.size, self.names, self.captions = size, names, captions
        self.items: tuple = ()
        self.core = 3
        self.gap = max(8, size // 5)
        self.split = max(16, int(size * 0.7))
        self.top = 24 if captions else 0
        self.setFixedHeight(self.top + size + (26 if names else 4))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        if icons is not None:
            icons.loaded.connect(lambda _url: self.update())

    def set_items(self, items, core: int = 3) -> None:
        self.items, self.core = tuple(items), core
        self.setToolTip(" → ".join(i.name for i in self.items[:core])
                        + ("；之后补 " + "、".join(i.name for i in self.items[core:]) if self.items[core:] else ""))
        self.setMinimumWidth(int(self.slot_width() * len(self.items) + self.split))
        self.update()

    def slot_width(self) -> float:
        return self.size + (max(self.gap, 92 - self.size) if self.names else self.gap)

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self.items:
            return
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        slot = self.slot_width()
        x = 0.0  # 图标、名字都和页面左边对齐
        for i, it in enumerate(self.items):
            if i == self.core:
                x += self.split
            if self.captions and i in (0, self.core):
                p.setFont(t.font("ui", 12))
                p.setPen(t.color("dim"))
                p.drawText(QRectF(x, 0, 260, 18), Qt.AlignLeft | Qt.AlignVCenter,
                           "按顺序做" if i == 0 else "之后补齐，不分先后")
            box = QRectF(x, self.top + 2, self.size, self.size)
            if i < min(self.core, len(self.items)) - 1:
                p.setPen(QPen(t.color("line"), 1.5))
                p.drawLine(QPointF(box.right() + 4, box.center().y()), QPointF(x + slot - 2, box.center().y()))
            paint_item_icon(p, t, self.icons, box, it.name, it.icon, it.owned, max(6, self.size * 0.16))
            if self.names:
                p.setFont(t.font("ui", 12))
                p.setPen(t.color("up") if it.owned else t.color("fog"))
                p.drawText(QRectF(x, box.bottom() + 5, slot - 6, 18), Qt.AlignLeft | Qt.AlignTop,
                           QFontMetrics(p.font()).elidedText(it.name, Qt.ElideRight, int(slot - 8)))
            x += slot
        p.end()


def wrap_names(names: list[str], fm: QFontMetrics, room: float) -> str:
    """把几个名字用顿号连起来，放不下时在顿号后面换行，不把一个名字拆成两半。"""
    lines, cur = [], ""
    for i, name in enumerate(names):
        part = name + ("、" if i < len(names) - 1 else "")
        if cur and fm.horizontalAdvance(cur + part) > room:
            lines.append(cur)
            cur = ""
        cur += part
    lines.append(cur)
    return "\n".join(lines) if len(lines) <= 2 else ""  # 太窄时只留图标，名字在悬停提示里


class RouteRow(QWidget):
    """一条三件套路线：图标、名字，右边是胜率和多少人这样出。"""

    def __init__(self, theme: Theme, icons: IconCache | None, route: BuildRoute, best: bool) -> None:
        super().__init__()
        self.theme, self.icons, self.route, self.best = theme, icons, route, best
        self.setFixedHeight(58)
        self.setToolTip(" → ".join(i.name for i in route.items))
        if icons is not None:
            icons.loaded.connect(lambda _url: self.update())

    def paintEvent(self, event) -> None:  # noqa: N802
        t, r = self.theme, self.route
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        x = 0.0
        for it in r.items:
            paint_item_icon(p, t, self.icons, QRectF(x, (h - 34) / 2, 34, 34), it.name, it.icon, it.owned, 6)
            x += 41
        right = 116
        p.setFont(t.font("ui", 13))
        p.setPen(t.color("chalk") if self.best else t.color("fog"))
        room = w - x - 12 - right
        p.drawText(QRectF(x + 8, 0, room, h), Qt.AlignLeft | Qt.AlignVCenter,
                   wrap_names([i.name for i in r.items], QFontMetrics(p.font()), room))
        p.setFont(t.font("num", 18, QFont.DemiBold))
        p.setPen(t.color("brass") if self.best else t.color("chalk"))
        p.drawText(QRectF(w - right, 6, right, 24), Qt.AlignRight | Qt.AlignVCenter,
                   "-" if r.win_rate is None else f"{r.win_rate:.1%}")
        p.setFont(t.font("ui", 12))
        p.setPen(t.color("dim"))
        p.drawText(QRectF(w - right, 31, right, 18), Qt.AlignRight | Qt.AlignVCenter, f"{r.pick:.0%} 的人这样出")
        p.end()


class ItemRow(QWidget):
    """候选装备的一行：图标、名字（和推荐理由）、多少人做、相对本英雄其他装备的胜率。"""

    def __init__(self, theme: Theme, icons: IconCache | None, option) -> None:
        super().__init__()
        self.theme, self.icons, self.option = theme, icons, option
        self.setFixedHeight(46)
        tip = f"{option.name}：{option.share:.0%} 的对局做过，胜率 {option.win_rate:.1%}（{games_text(option.games)}）"
        if option.reason:
            tip += f"\n{option.reason}"
        self.setToolTip(tip)
        if icons is not None:
            icons.loaded.connect(lambda url: url == option.icon and self.update())

    def paintEvent(self, event) -> None:  # noqa: N802
        t, o = self.theme, self.option
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        paint_item_icon(p, t, self.icons, QRectF(0, (h - 34) / 2, 34, 34), o.name, o.icon, o.owned, 6)
        x, right = 46, 132
        room = w - x - right
        name = o.name + ("（已做）" if o.owned else "")
        sub = o.reason or "、".join(o.tags)
        p.setFont(t.font("ui", 14))
        p.setPen(t.color("chalk"))
        name = QFontMetrics(p.font()).elidedText(name, Qt.ElideRight, int(room))
        if sub:
            p.drawText(QRectF(x, 3, room, h / 2), Qt.AlignLeft | Qt.AlignVCenter, name)
            p.setFont(t.font("ui", 12))
            p.setPen(t.color("brass") if o.reason else t.color("dim"))
            p.drawText(QRectF(x, h / 2, room, h / 2 - 4), Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetrics(p.font()).elidedText(sub, Qt.ElideRight, int(room)))
        else:
            p.drawText(QRectF(x, 0, room, h), Qt.AlignLeft | Qt.AlignVCenter, name)
        p.setFont(t.font("ui", 12))
        p.setPen(t.color("dim"))
        p.drawText(QRectF(w - right, 0, 70, h), Qt.AlignRight | Qt.AlignVCenter, f"{o.share:.0%} 做过")
        p.setFont(t.font("num", 14, QFont.DemiBold))
        p.setPen(t.delta_color(o.delta_pp))
        p.drawText(QRectF(w - 60, 0, 60, h), Qt.AlignRight | Qt.AlignVCenter, f"{o.delta_pp:+.1f}%")
        p.end()


class Chip(QFrame):
    removed = Signal(int)

    def __init__(self, theme: Theme, icons: IconCache | None, key: int, text: str, rarity: str = "silver") -> None:
        super().__init__()
        self.setObjectName("chip")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 4, 12, 4)
        lay.setSpacing(8)
        icon = HexIcon(theme, icons, 34, zoom=0.86)
        icon.set_icon(icons.augment_url(key) if icons else "", text, f"rarity:{rarity}")
        lay.addWidget(icon)
        lay.addWidget(label(text), 1)
        x = QPushButton("移除")
        x.setProperty("kind", "link")
        x.setCursor(Qt.PointingHandCursor)
        x.clicked.connect(lambda: self.removed.emit(key))
        lay.addWidget(x)
