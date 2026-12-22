"""当前英雄的页头、选人时的胜率对比。"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from hexaram.data.icon_urls import champion_icon_url
from hexaram.engine import ChampionOption
from hexaram.ui.icons import IconCache
from hexaram.ui.theme import Theme
from hexaram.ui.widgets.bars import delta_axis, paint_delta_bar
from hexaram.ui.widgets.basic import label
from hexaram.ui.widgets.icons import HexIcon, paint_hex_icon
from hexaram.ui.wording import games_text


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
