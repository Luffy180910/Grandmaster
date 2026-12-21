"""自绘控件：头像、侧栏导航、状态行、结论、海克斯卡片、胜率条、出装路线。"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from hexaram.engine import CardAdvice, ChampionOption
from hexaram.engine.items import BuildRoute
from hexaram.ui.icons import IconCache
from hexaram.ui.theme import Theme, avatar_pixmap, hex_path, paint_facets, paint_tier_badge


def label(text: str = "", role: str | None = None, wrap: bool = False) -> QLabel:
    lb = QLabel(text)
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


# ====================================================================== 侧栏
class HexAvatar(QWidget):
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


class NavButton(QAbstractButton):
    def __init__(self, theme: Theme, text: str) -> None:
        super().__init__()
        self.theme = theme
        self.setText(text)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(40)
        self.setFocusPolicy(Qt.StrongFocus)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(180, 40)

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect()
        active = self.isChecked()
        if active:
            bg = t.color("accent")
            bg.setAlpha(22)
            p.fillRect(r, bg)
            p.fillRect(QRectF(0, 10, 2, r.height() - 20), t.color("accent"))
        p.setFont(t.font("ui", 14, QFont.DemiBold if active else QFont.Normal))
        p.setPen(t.color("chalk") if active or self.underMouse() else t.color("fog"))
        p.drawText(QRectF(24, 0, r.width() - 30, r.height()), Qt.AlignVCenter | Qt.AlignLeft, self.text())
        if self.hasFocus():
            p.setPen(QPen(t.color("accent"), 1, Qt.DotLine))
            p.drawRect(r.adjusted(1, 1, -2, -2))
        p.end()

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()


class StatusRow(QWidget):
    COLORS = {"ok": "up", "warn": "brass", "error": "down", "off": "dim"}

    def __init__(self, theme: Theme, title: str) -> None:
        super().__init__()
        self.theme = theme
        self.state = "off"
        lay = QVBoxLayout(self)
        lay.setContentsMargins(36, 2, 12, 2)
        lay.setSpacing(0)
        self.title = label(title, "faint")
        self.title.setStyleSheet("font-size: 11px;")
        self.text = label("", "muted")
        self.text.setWordWrap(True)
        self.text.setStyleSheet("font-size: 12px;")
        lay.addWidget(self.title)
        lay.addWidget(self.text)

    def set_status(self, text: str, state: str) -> None:
        self.state = state
        short = text if len(text) <= 40 else text[:38] + "…"
        self.text.setText(short)
        self.setToolTip(text)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        color = self.theme.color(self.COLORS.get(self.state, "dim"))
        y = self.title.geometry().center().y()
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(26, y), 3, 3)
        p.end()


# ====================================================================== 结论
class Verdict(QWidget):
    """每页最上面的一句话结论（文楷），下面一行补充说明。"""

    def __init__(self, theme: Theme, placeholder: str) -> None:
        super().__init__()
        self.theme = theme
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.main = QLabel(placeholder)
        self.main.setWordWrap(True)
        self.sub = label("", "muted", wrap=True)
        self.sub.hide()
        lay.addWidget(self.main)
        lay.addWidget(self.sub)
        self.set_placeholder(placeholder)

    def _style(self, muted: bool) -> None:
        f = self.theme.font("kai", 24 if not muted else 18)
        self.main.setFont(f)
        self.main.setStyleSheet(f"color: {self.theme.palette.fog if muted else self.theme.palette.chalk};")

    def set_placeholder(self, text: str) -> None:
        self._style(True)
        self.main.setText(text)
        self.sub.hide()

    def set_text(self, main: str, sub: str = "") -> None:
        self._style(False)
        self.main.setText(main)
        self.sub.setText(sub)
        self.sub.setVisible(bool(sub))

    def text(self) -> str:
        return self.main.text()


# ====================================================================== 海克斯卡片
class TierBadge(QWidget):
    def __init__(self, theme: Theme, size: int = 44) -> None:
        super().__init__()
        self.theme = theme
        self.tier = "D"
        self.setFixedSize(size, size)

    def set_tier(self, tier: str) -> None:
        self.tier = tier
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        w = self.width()
        paint_tier_badge(p, self.theme, QPointF(w / 2, w / 2), w / 2 - 2, self.tier)
        p.end()


class AugmentCardView(QFrame):
    ownedClicked = Signal(int)

    def __init__(self, theme: Theme) -> None:
        super().__init__()
        self.theme = theme
        self.setObjectName("card")
        self.augment_id: int | None = None
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 12)
        lay.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(12)
        self.badge = TierBadge(theme)
        names = QVBoxLayout()
        names.setSpacing(0)
        self.name = QLabel()
        self.name.setFont(theme.font("ui", 16, QFont.DemiBold))
        self.name.setWordWrap(True)
        self.rarity = label("", "faint")
        names.addWidget(self.name)
        names.addWidget(self.rarity)
        top.addWidget(self.badge, 0, Qt.AlignTop)
        top.addLayout(names, 1)
        lay.addLayout(top)

        row = QHBoxLayout()
        self.delta = QLabel()
        self.delta.setFont(theme.font("num", 30, QFont.DemiBold))
        self.stats = label("", "muted")
        self.stats.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(self.delta)
        row.addStretch(1)
        row.addWidget(self.stats)
        lay.addLayout(row)

        self.advice = QLabel()
        self.advice.setFont(theme.font("ui", 13, QFont.DemiBold))
        self.advice.setWordWrap(True)
        self.band = QLabel()  # 分段对比：前 5% 和娱乐局差得明显时才显示
        self.band.setFont(theme.font("ui", 12))
        self.band.setWordWrap(True)
        self.band.hide()
        self.reasons = label("", "faint", wrap=True)
        lay.addWidget(self.advice)
        lay.addWidget(self.band)
        lay.addWidget(self.reasons, 1)

        self.btn_owned = QPushButton("我选了这张")
        self.btn_owned.setProperty("kind", "link")
        self.btn_owned.setCursor(Qt.PointingHandCursor)
        self.btn_owned.clicked.connect(lambda: self.augment_id is not None and self.ownedClicked.emit(self.augment_id))
        lay.addWidget(self.btn_owned, 0, Qt.AlignRight)

    def set_card(self, card: CardAdvice, band_gap=None) -> None:
        t, s = self.theme, card.score
        self.augment_id = s.augment.id
        self.badge.set_tier(s.tier)
        self.name.setText(s.augment.name)
        rank = f"，本英雄第 {s.rank}/{s.rank_total}" if s.rank else ""
        self.rarity.setText(f"{s.augment.rarity_label}{rank}")
        self.delta.setText(f"{s.delta_pp:+.1f}%")
        self.delta.setStyleSheet(f"color: {t.delta_color(s.delta_pp).name()};")
        self.stats.setText(f"胜率 {s.win_rate:.1%}\n{games_text(s.games) if s.games else '本英雄无样本'}")
        self.advice.setText(card.label)
        color = t.palette.brass if card.is_best or card.action == "reroll" else t.palette.fog
        self.advice.setStyleSheet(f"color: {color};")
        self.set_band_gap(band_gap)
        reasons = list(s.reasons) + ([f"注意：{s.unreliable}"] if s.unreliable else [])
        self.reasons.setText("\n".join(reasons))
        self.setProperty("best", "true" if card.is_best else "false")
        self.style().unpolish(self)
        self.style().polish(self)


    def set_band_gap(self, gap) -> None:
        """gap 为 hexaram.engine.BandGap 或 None。"""
        if gap is None:
            self.band.hide()
            return
        color = self.theme.palette.up if gap.favors_high else self.theme.palette.down
        self.band.setText(gap.text)
        self.band.setToolTip(gap.detail)
        self.band.setStyleSheet(f"color: {color};")
        self.band.show()


class EmptyHint(QFrame):
    def __init__(self, theme: Theme, text: str) -> None:
        super().__init__()
        self.theme = theme
        self.setObjectName("empty")
        self.setMinimumHeight(150)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(96, 20, 24, 20)
        self.text = label(text, "muted", wrap=True)
        lay.addWidget(self.text)

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(52, self.height() / 2)
        p.setPen(QPen(self.theme.color("line"), 1.5))
        p.drawPath(hex_path(c, 26))
        paint_facets(p, c, 26, self.theme.color("dim"), 90)
        p.end()


# ====================================================================== 胜率条
class ChampionBars(QWidget):
    """当前英雄、替补席、队友的胜率对比：每行一条以「当前英雄」为零点的发散条。"""

    ROW_H = 46
    SOURCE = {"current": "当前", "bench": "替补席", "teammate": "队友"}

    def __init__(self, theme: Theme, compact: bool = False) -> None:
        super().__init__()
        self.theme = theme
        self.compact = compact
        # 紧凑模式用于叠在客户端上的悬浮面板
        self.ROW_H = 34 if compact else 46
        self._cols = (76, 50, 56, 70, 48) if compact else (150, 64, 76, 120, 70)
        self.options: list[ChampionOption] = []
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumHeight(self.ROW_H)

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
        name_w, chip_w, wr_w, bar_min, tail = self._cols
        fs = 13 if self.compact else 14
        bar_x = name_w + chip_w + wr_w + (10 if self.compact else 16)
        bar_w = max(bar_min, w - bar_x - tail)
        mid = bar_x + bar_w / 2
        scale_pp = max(3.0, max(abs(o.delta_pp) for o in self.options) * 1.1)

        for i, o in enumerate(self.options):
            y = i * self.ROW_H
            cy = y + self.ROW_H / 2
            dimmed = o.source == "teammate"
            text = t.color("chalk")
            if dimmed:
                text.setAlpha(150)
            if o.recommended:
                text = t.color("brass")

            # 名字
            p.setFont(t.font("ui", fs, QFont.DemiBold if o.source != "teammate" else QFont.Normal))
            p.setPen(text)
            name_rect = QRectF(4, y, name_w - 8, self.ROW_H)
            if o.recommended:
                p.fillPath(hex_path(QPointF(10, cy), 5), t.color("brass"))
                name_rect.adjust(14, 0, 0, 0)
            p.drawText(name_rect, Qt.AlignVCenter | Qt.AlignLeft,
                       QFontMetrics(p.font()).elidedText(o.name, Qt.ElideRight, int(name_rect.width())))

            # 来源
            chip = QRectF(name_w, y, chip_w - 8, self.ROW_H)
            p.setFont(t.font("ui", 12))
            p.setPen(t.color("accent") if o.source == "current" else t.color("dim"))
            p.drawText(chip, Qt.AlignVCenter | Qt.AlignLeft, self.SOURCE.get(o.source, o.source))

            # 胜率
            p.setFont(t.font("num", fs + 1, QFont.DemiBold))
            p.setPen(text)
            p.drawText(QRectF(name_w + chip_w, y, wr_w, self.ROW_H), Qt.AlignVCenter | Qt.AlignRight, f"{o.win_rate:.1%}")

            # 发散条
            p.setPen(QPen(t.color("hair"), 1))
            p.drawLine(QPointF(mid, y + 10), QPointF(mid, y + self.ROW_H - 10))
            if o.source == "current":
                p.setBrush(t.color("accent"))
                p.setPen(Qt.NoPen)
                p.drawPath(hex_path(QPointF(mid, cy), 5))
                p.setFont(t.font("ui", 12))
                p.setPen(t.color("fog"))
                p.drawText(QRectF(mid + 10, y, 120, self.ROW_H), Qt.AlignVCenter | Qt.AlignLeft, "基准")
            else:
                length = (bar_w / 2) * min(1.0, abs(o.delta_pp) / scale_pp)
                color = t.delta_color(o.delta_pp)
                if dimmed:
                    color.setAlpha(140)
                x0 = mid if o.delta_pp >= 0 else mid - length
                path = QPainterPath()
                path.addRoundedRect(QRectF(x0, cy - 5, max(2.0, length), 10), 2, 2)
                p.fillPath(path, color)
                p.setFont(t.font("num", 13))
                p.setPen(color)
                if self.compact:  # 紧凑模式统一写在条形右边，避免和胜率挤在一起
                    p.drawText(QRectF(bar_x + bar_w, y, tail - 2, self.ROW_H), Qt.AlignVCenter | Qt.AlignRight, f"{o.delta_pp:+.1f}%")
                elif o.delta_pp >= 0:
                    p.drawText(QRectF(mid + length + 6, y, 70, self.ROW_H), Qt.AlignVCenter | Qt.AlignLeft, f"{o.delta_pp:+.1f}%")
                else:
                    p.drawText(QRectF(mid - length - 76, y, 70, self.ROW_H), Qt.AlignVCenter | Qt.AlignRight, f"{o.delta_pp:+.1f}%")

            if i < len(self.options) - 1:
                p.setPen(QPen(t.color("hair"), 1))
                p.drawLine(QPointF(0, y + self.ROW_H - 0.5), QPointF(w, y + self.ROW_H - 0.5))
        p.end()


# ====================================================================== 分段按钮
class Segmented(QWidget):
    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], current: str) -> None:
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(-1)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, QPushButton] = {}
        for key, text in options:
            b = QPushButton(text)
            b.setProperty("kind", "seg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setChecked(key == current)
            b.clicked.connect(lambda _=False, k=key: self.changed.emit(k))
            self.group.addButton(b)
            self.buttons[key] = b
            lay.addWidget(b)
        self.current = current
        self.changed.connect(lambda k: setattr(self, "current", k))


# ====================================================================== 出装
class ItemTile(QWidget):
    def __init__(self, theme: Theme, icons: IconCache | None) -> None:
        super().__init__()
        self.theme = theme
        self.icons = icons
        self.name = ""
        self.icon_url = ""
        self.owned = False
        self.setFixedSize(96, 76)
        if icons is not None:
            icons.loaded.connect(lambda url: url == self.icon_url and self.update())

    def set_item(self, name: str, icon_url: str, owned: bool) -> None:
        self.name, self.icon_url, self.owned = name, icon_url, owned
        self.setToolTip(name + ("（已做出）" if owned else ""))
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        box = QRectF((self.width() - 44) / 2, 2, 44, 44)
        pm = self.icons.get(self.icon_url) if self.icons else None
        clip = QPainterPath()
        clip.addRoundedRect(box, 6, 6)
        if pm is not None:
            p.setClipPath(clip)
            p.drawPixmap(box.toRect(), pm)
            p.setClipping(False)
        else:
            p.fillPath(clip, t.color("panel"))
            p.setFont(t.font("kai", 20))
            p.setPen(t.color("fog"))
            p.drawText(box, Qt.AlignCenter, self.name[:1])
        if self.owned:
            p.setPen(QPen(t.color("up"), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(box, 6, 6)
        p.setFont(t.font("ui", 12))
        p.setPen(t.color("up") if self.owned else t.color("fog"))
        p.drawText(QRectF(0, 50, self.width(), 24), Qt.AlignHCenter | Qt.AlignTop,
                   QFontMetrics(p.font()).elidedText(self.name, Qt.ElideRight, self.width() - 4))
        p.end()


class Chevron(QWidget):
    def __init__(self, theme: Theme) -> None:
        super().__init__()
        self.theme = theme
        self.setFixedSize(18, 48)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(self.theme.color("dim"), 1.6))
        p.drawPolyline([QPointF(5, 17), QPointF(12, 24), QPointF(5, 31)])
        p.end()


class RouteRow(QWidget):
    """一条三件套路线：一排小图标，右边是胜率和多少人这样出。"""

    def __init__(self, theme: Theme, icons: IconCache | None, route: BuildRoute, best: bool) -> None:
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 8, 0, 8)
        lay.setSpacing(12)
        strip = BuildStrip(theme, icons, size=34, names=True)
        strip.set_items(route.items, core=len(route.items))
        lay.addWidget(strip, 1)
        right = QVBoxLayout()
        right.setSpacing(2)
        wr = QLabel("-" if route.win_rate is None else f"{route.win_rate:.1%}")
        wr.setFont(theme.font("num", 18, QFont.DemiBold))
        wr.setStyleSheet(f"color: {theme.palette.brass if best else theme.palette.chalk};")
        meta = label(f"{games_text(route.games)}，{route.pick:.1%} 的人这样出", "faint")
        right.addWidget(wr, 0, Qt.AlignRight)
        right.addWidget(meta, 0, Qt.AlignRight)
        lay.addLayout(right)


class Chip(QFrame):
    removed = Signal(int)

    def __init__(self, theme: Theme, key: int, text: str) -> None:
        super().__init__()
        self.setObjectName("card")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 3, 4, 3)
        lay.setSpacing(4)
        lay.addWidget(QLabel(text))
        x = QPushButton("移除")
        x.setProperty("kind", "link")
        x.setCursor(Qt.PointingHandCursor)
        x.clicked.connect(lambda: self.removed.emit(key))
        lay.addWidget(x)


def paint_item_icon(p: QPainter, theme: Theme, icons: IconCache | None, box: QRectF, name: str, icon: str,
                    owned: bool, radius: float = 6) -> None:
    """画一个装备图标；没有图标时用装备名的第一个字代替。已做出的描一圈绿色。"""
    clip = QPainterPath()
    clip.addRoundedRect(box, radius, radius)
    pm = icons.get(icon) if icons else None
    if pm is not None:
        p.setClipPath(clip)
        p.drawPixmap(box.toRect(), pm)
        p.setClipping(False)
    else:
        p.fillPath(clip, theme.color("panel"))
        p.setFont(theme.font("kai", max(10, int(box.height() * 0.42))))
        p.setPen(theme.color("fog"))
        p.drawText(box, Qt.AlignCenter, name[:1])
    if owned:
        p.setPen(QPen(theme.color("up"), 2))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(box, radius, radius)


class BuildStrip(QWidget):
    """完整六件：三件套、鞋、后两件排成一排，三件套和后面之间留一点空隙。"""

    def __init__(self, theme: Theme, icons: IconCache | None, size: int = 44, names: bool = True) -> None:
        super().__init__()
        self.theme = theme
        self.icons = icons
        self.size = size
        self.names = names
        self.items: tuple = ()
        self.core = 3
        self.gap = max(6, size // 5)
        self.split = max(14, size // 2)
        self.setFixedHeight(size + (22 if names else 0))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        if icons is not None:
            icons.loaded.connect(lambda _url: self.update())

    def set_items(self, items, core: int = 3) -> None:
        self.items, self.core = tuple(items), core
        self.setToolTip(" → ".join(i.name for i in self.items))
        self.setMinimumWidth(int(self.slot_width() * len(self.items) + self.split))
        self.update()

    def slot_width(self) -> float:
        return self.size + (self.gap if not self.names else max(self.gap, 72 - self.size))

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self.items:
            return
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        slot = self.slot_width()
        x = 0.0
        for i, it in enumerate(self.items):
            if i == self.core:
                x += self.split
            box = QRectF(x + (slot - self.size) / 2 if self.names else x, 0, self.size, self.size)
            paint_item_icon(p, t, self.icons, box, it.name, it.icon, it.owned)
            if self.names:
                p.setFont(t.font("ui", 11))
                p.setPen(t.color("up") if it.owned else t.color("fog"))
                p.drawText(QRectF(x, self.size + 4, slot, 18), Qt.AlignHCenter | Qt.AlignTop,
                           QFontMetrics(p.font()).elidedText(it.name, Qt.ElideRight, int(slot - 2)))
            x += slot
        p.end()


class ItemRow(QWidget):
    """候选装备的一行：图标、名字（和推荐理由）、多少人做、相对胜率。"""

    def __init__(self, theme: Theme, icons: IconCache | None, option) -> None:
        super().__init__()
        self.theme, self.icons, self.option = theme, icons, option
        self.setFixedHeight(44)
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
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        h = self.height()
        paint_item_icon(p, t, self.icons, QRectF(0, (h - 30) / 2, 30, 30), o.name, o.icon, o.owned, 5)
        right = 150
        name_w = self.width() - 42 - right
        p.setFont(t.font("ui", 13, QFont.DemiBold if o.reason else QFont.Normal))
        p.setPen(t.color("brass") if o.reason else t.color("chalk"))
        name = o.name + ("（已做）" if o.owned else "")
        if o.reason or o.tags:
            p.drawText(QRectF(42, 3, name_w, h / 2), Qt.AlignLeft | Qt.AlignBottom,
                       QFontMetrics(p.font()).elidedText(name, Qt.ElideRight, int(name_w)))
            p.setFont(t.font("ui", 11))
            p.setPen(t.color("brass") if o.reason else t.color("dim"))
            sub = o.reason or "、".join(o.tags)
            p.drawText(QRectF(42, h / 2 + 1, name_w, h / 2 - 3), Qt.AlignLeft | Qt.AlignTop,
                       QFontMetrics(p.font()).elidedText(sub, Qt.ElideRight, int(name_w)))
        else:
            p.drawText(QRectF(42, 0, name_w, h), Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetrics(p.font()).elidedText(name, Qt.ElideRight, int(name_w)))
        p.setFont(t.font("ui", 12))
        p.setPen(t.color("dim"))
        p.drawText(QRectF(self.width() - right, 0, 80, h), Qt.AlignRight | Qt.AlignVCenter, f"{o.share:.0%} 做过")
        p.setFont(t.font("num", 13, QFont.DemiBold))
        p.setPen(t.delta_color(o.delta_pp))
        p.drawText(QRectF(self.width() - 62, 0, 62, h), Qt.AlignRight | Qt.AlignVCenter, f"{o.delta_pp:+.1f}%")
        p.end()
