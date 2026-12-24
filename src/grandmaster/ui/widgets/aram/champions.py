"""当前英雄的页头、选人时的胜率对比。"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QFontMetrics, QPainter
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from grandmaster.data.icon_urls import champion_icon_url
from grandmaster.engine.aram import ChampionOption
from grandmaster.ui.icons import IconCache
from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.shapes import fill, frame
from grandmaster.ui.widgets.bars import delta_axis, paint_delta_bar
from grandmaster.ui.widgets.basic import label
from grandmaster.ui.widgets.icons import IconWidget, Portrait, paint_icon
from grandmaster.ui.wording import games_text


class ChampionHeader(QWidget):
    """海克斯页和出装页顶部：现在看的是哪个英雄。"""

    def __init__(self, theme: Theme, icons: IconCache | None) -> None:
        super().__init__()
        self.theme = theme
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)
        self.portrait = Portrait(theme, icons, 56)
        lay.addWidget(self.portrait)
        text = QVBoxLayout()
        text.setSpacing(2)
        self.name = label("还没有选择英雄", "feature")
        self.meta = label("在右边搜索，或者在「英雄」页点一个头像", "muted", wrap=True)
        self.meta.setMinimumWidth(190)
        text.addStretch(1)
        text.addWidget(self.name)
        text.addWidget(self.meta)
        text.addStretch(1)
        lay.addLayout(text, 1)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(16)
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


class ChampionBars(IconWidget):
    """当前英雄、替补席、队友的胜率对比：每行一个头像和一条以「当前英雄」为零点的横条。

    推荐换的那个用强调色，队友的（换不到）淡一些。
    """

    SOURCE = {"current": "你现在的英雄", "bench": "替补席", "teammate": "队友"}
    SHORT = {"current": "当前", "bench": "替补席", "teammate": "队友"}

    def __init__(self, theme: Theme, icons: IconCache | None = None, compact: bool = False) -> None:
        super().__init__(theme, icons)
        self.compact = compact
        self.ROW_H = 36 if compact else 60  # 紧凑模式用于叠在客户端上的悬浮面板
        self.options: list[ChampionOption] = []
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumHeight(self.ROW_H)
        if not compact:
            self.setMaximumWidth(760)

    def set_options(self, options: list[ChampionOption]) -> None:
        self.options = options
        self.setFixedHeight(max(1, len(options)) * self.ROW_H + 1)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self.options:
            return
        p = QPainter(self)
        paint = self._paint_compact if self.compact else self._paint_row
        for i, o in enumerate(self.options):
            fill(p, 0, i * self.ROW_H, self.width(), 1, self.theme.color("line-soft"))
            paint(p, o, i * self.ROW_H + 1)
        fill(p, 0, len(self.options) * self.ROW_H, self.width(), 1, self.theme.color("line-soft"))
        p.end()

    def _face(self, p: QPainter, o: ChampionOption, y: float, size: int) -> None:
        t = self.theme
        box = QRectF(0, y + (self.ROW_H - 1 - size) // 2, size, size)
        p.setOpacity(0.7 if o.source == "teammate" else 1.0)
        paint_icon(p, t, self.icons, champion_icon_url(o.champion_id), box, o.name)
        p.setOpacity(1.0)
        if o.recommended:
            frame(p, box, t.color("accent"), 2)

    def _paint_row(self, p: QPainter, o: ChampionOption, y: float) -> None:
        t, h = self.theme, self.ROW_H - 1
        self._face(p, o, y, 40)
        name_x, name_w, rate_w = 56, 176, 76
        quiet = o.source == "teammate"
        p.setFont(t.font("row-title"))
        p.setPen(t.color("ink-2" if quiet else "ink"))
        p.drawText(QRectF(name_x, y + 8, name_w, 24), Qt.AlignVCenter | Qt.AlignLeft,
                   QFontMetrics(p.font()).elidedText(o.name, Qt.ElideRight, name_w - 6))
        p.setFont(t.font("small"))
        p.setPen(t.color("accent" if o.recommended else "fig-cap-ink"))
        p.drawText(QRectF(name_x, y + 32, name_w, 18), Qt.AlignVCenter | Qt.AlignLeft,
                   "建议换成他" if o.recommended else self.SOURCE.get(o.source, o.source))
        p.setFont(t.font("stat", 18))
        p.setPen(t.color("ink-2" if quiet else "ink"))
        p.drawText(QRectF(name_x + name_w, y, rate_w, h), Qt.AlignVCenter | Qt.AlignRight, f"{o.win_rate:.1%}")
        if o.source != "current":
            x = name_x + name_w + rate_w + 24
            bar = QRectF(x, y, max(60.0, self.width() - x), h)
            zero, per = delta_axis(bar, [q.delta_pp for q in self.options])
            paint_delta_bar(p, t, bar, o.delta_pp, zero, per, "accent" if o.recommended else "ink-4" if quiet else "ink-3")

    def _paint_compact(self, p: QPainter, o: ChampionOption, y: float) -> None:
        t, h, w = self.theme, self.ROW_H - 1, self.width()
        self._face(p, o, y, 26)
        name_x, rate_w, delta_w = 36, 58, 58
        main = "accent" if o.recommended else "ink-2" if o.source == "teammate" else "ink"
        p.setFont(t.font("cell"))
        p.setPen(t.color(main))
        fm = QFontMetrics(p.font())
        name = fm.elidedText(o.name, Qt.ElideRight, w - name_x - rate_w - delta_w - 44)
        p.drawText(QRectF(name_x, y, w, h), Qt.AlignVCenter | Qt.AlignLeft, name)
        p.setFont(t.font("small", 11))
        p.setPen(t.color("fig-cap-ink"))
        p.drawText(QRectF(name_x + fm.horizontalAdvance(name) + 6, y + 1, 50, h), Qt.AlignVCenter | Qt.AlignLeft,
                   self.SHORT.get(o.source, o.source))
        p.setFont(t.font("data"))
        p.setPen(t.color(main))
        p.drawText(QRectF(w - delta_w - rate_w, y, rate_w, h), Qt.AlignVCenter | Qt.AlignRight, f"{o.win_rate:.1%}")
        if o.source != "current":
            p.setFont(t.font("data", 13))
            p.setPen(t.delta_color(o.delta_pp))
            p.drawText(QRectF(w - delta_w, y, delta_w, h), Qt.AlignVCenter | Qt.AlignRight, f"{o.delta_pp:+.1f}%")
