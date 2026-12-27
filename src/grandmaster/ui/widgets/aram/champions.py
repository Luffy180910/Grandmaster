"""当前英雄的页头、选人时的胜率对比。"""

from __future__ import annotations

from typing import Callable, Sequence

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QFontMetrics, QPainter
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from grandmaster.data.icon_urls import champion_icon_url
from grandmaster.engine.aram import ChampionOption
from grandmaster.services.aram.bench import CANCELLED, GONE, LANDED, OFFLINE, TOO_LATE, Try
from grandmaster.ui.icons import IconCache
from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.shapes import fill, frame
from grandmaster.ui.widgets.bars import delta_axis, paint_delta_bar
from grandmaster.ui.widgets.basic import label
from grandmaster.ui.widgets.icons import IconWidget, Portrait, paint_icon
from grandmaster.ui.wording import games_text


def relevant_swap(swap: Try | None, options: Sequence[ChampionOption]) -> Try | None:
    """这次换人结果和当前这一组选人行还对不对得上（自己后来又掷骰子换走后，不再挂着旧提示）。"""
    if swap is None:
        return None
    if swap.end == LANDED:
        return swap if any(o.source == "current" and o.champion_id == swap.champion for o in options) else None
    if swap.end == GONE:
        return swap if not any(o.source == "bench" and o.champion_id == swap.champion for o in options) else None
    return swap if any(o.source == "bench" and o.champion_id == swap.champion for o in options) else None


def swap_note_text(swap: Try | None, name: Callable[[int], str], has_bench: bool = False) -> str:
    """选人建议里的换人状态说明；还没点过时，紧凑面板写一句点击提示。"""
    if swap is None:
        return "点替补席英雄直接换，再点取消" if has_bench else ""
    hero = f"「{name(swap.champion)}」"
    said, status = (swap.reply.message, swap.reply.status) if swap.reply else ("", 0)
    if not swap.end:
        return f"正在换{hero}，再点一次取消"
    if swap.end == LANDED:
        return f"已换到{hero}，{swap.took:.2f} 秒"
    if swap.end == CANCELLED:
        return f"已取消换{hero}"
    if swap.end == GONE:
        return f"替补席上没有{hero}了"
    if swap.end == OFFLINE:
        return f"没连上客户端（{said}）" if said else "没连上客户端"
    if status >= 300:
        return f"没换到{hero}，客户端不让换（{said or status}）"
    return f"没换到{hero}，试了 {swap.times} 次"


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

    推荐换的那个用强调色，队友的（换不到）淡一些；替补席那几行可以直接点一下秒换，再点一次取消。
    """

    swapClicked = Signal(int)

    SOURCE = {"current": "你现在的英雄", "bench": "替补席", "teammate": "队友"}
    SHORT = {"current": "当前", "bench": "替补席", "teammate": "队友"}

    def __init__(self, theme: Theme, icons: IconCache | None = None, compact: bool = False) -> None:
        super().__init__(theme, icons)
        self.compact = compact
        self.ROW_H = 36 if compact else 60  # 紧凑模式用于叠在客户端上的悬浮面板
        self.options: list[ChampionOption] = []
        self.swap: Try | None = None
        self._hover = -1
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumHeight(self.ROW_H)
        if not compact:
            self.setMaximumWidth(760)

    def set_options(self, options: list[ChampionOption]) -> None:
        self.options = options
        if not (0 <= self._hover < len(options) and options[self._hover].source == "bench"):
            self._set_hover(-1)
        self.setFixedHeight(max(1, len(options)) * self.ROW_H + 1)
        self.update()

    def set_swap(self, swap: Try | None) -> None:
        self.swap = swap
        self.update()

    def bench_row_at(self, y: float) -> int:
        i = int(y // self.ROW_H)
        return i if 0 <= i < len(self.options) and self.options[i].source == "bench" else -1

    def _set_hover(self, i: int) -> None:
        if i != self._hover:
            self._hover = i
            self.setCursor(Qt.PointingHandCursor if i >= 0 else Qt.ArrowCursor)
            self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self._set_hover(self.bench_row_at(event.position().y()))

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._set_hover(-1)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        i = self.bench_row_at(event.position().y())
        if event.button() == Qt.LeftButton and i >= 0:
            self.swapClicked.emit(self.options[i].champion_id)

    def row_caption(self, o: ChampionOption, hovered: bool = False) -> tuple[str, str]:
        """这一行的副标题（或紧凑标签）和墨色。"""
        s = self.swap
        same = s is not None and s.champion == o.champion_id
        if o.source == "bench":
            if same and not s.end:
                return ("取消", "ink") if self.compact and hovered else ("正在换", "ink") if self.compact else (
                    "正在换，再点取消", "accent" if o.recommended else "ink")
            if same and s.end == CANCELLED:
                return ("点此换" if hovered else "已取消", "ink-2") if self.compact else (
                    "已取消，点一下换", "accent" if o.recommended else "ink-2")
            if same and s.end == TOO_LATE:
                return ("再试" if hovered else "没换到", "ink-2") if self.compact else (
                    "没换到，点一下再试", "accent" if o.recommended else "ink-2")
            if same and s.end == OFFLINE:
                return ("没连上", "ink-2") if self.compact else ("没连上客户端", "accent" if o.recommended else "ink-2")
            if self.compact:
                return ("点此换" if hovered else "替补席", "ink-2" if hovered else "fig-cap-ink")
            if o.recommended:
                return ("建议换成他，点一下换", "accent")
            return ("替补席，点一下换", "ink-2" if hovered else "fig-cap-ink")
        if o.source == "current" and same and s.end == LANDED:
            return ("已换到", "ink-2") if self.compact else ("你现在的英雄，已换到", "ink-2")
        if o.source == "teammate" and same and s.end == GONE:
            return ("被拿了", "fig-cap-ink") if self.compact else ("队友，已被拿走", "fig-cap-ink")
        text = (self.SHORT if self.compact else self.SOURCE).get(o.source, o.source)
        return (text, "fig-cap-ink")

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self.options:
            return
        p = QPainter(self)
        paint = self._paint_compact if self.compact else self._paint_row
        for i, o in enumerate(self.options):
            fill(p, 0, i * self.ROW_H, self.width(), 1, self.theme.color("line-soft"))
            hovered = i == self._hover
            waiting = o.source == "bench" and self.swap is not None and not self.swap.end and self.swap.champion == o.champion_id
            if hovered or waiting:
                fill(p, 0, i * self.ROW_H + 1, self.width(), self.ROW_H - 1, self.theme.color("hover-row"))
            paint(p, o, i * self.ROW_H + 1, hovered)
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

    def _paint_row(self, p: QPainter, o: ChampionOption, y: float, hovered: bool = False) -> None:
        t, h = self.theme, self.ROW_H - 1
        self._face(p, o, y, 40)
        name_x, name_w, rate_w = 56, 176, 76
        quiet = o.source == "teammate"
        p.setFont(t.font("row-title"))
        p.setPen(t.color("ink-2" if quiet else "ink"))
        p.drawText(QRectF(name_x, y + 8, name_w, 24), Qt.AlignVCenter | Qt.AlignLeft,
                   QFontMetrics(p.font()).elidedText(o.name, Qt.ElideRight, name_w - 6))
        caption, cap_color = self.row_caption(o, hovered)
        p.setFont(t.font("small"))
        p.setPen(t.color(cap_color))
        p.drawText(QRectF(name_x, y + 32, name_w, 18), Qt.AlignVCenter | Qt.AlignLeft, caption)
        p.setFont(t.font("stat", 18))
        p.setPen(t.color("ink-2" if quiet else "ink"))
        p.drawText(QRectF(name_x + name_w, y, rate_w, h), Qt.AlignVCenter | Qt.AlignRight, f"{o.win_rate:.1%}")
        if o.source != "current":
            x = name_x + name_w + rate_w + 24
            bar = QRectF(x, y, max(60.0, self.width() - x), h)
            zero, per = delta_axis(bar, [q.delta_pp for q in self.options])
            paint_delta_bar(p, t, bar, o.delta_pp, zero, per, "accent" if o.recommended else "ink-4" if quiet else "ink-3")

    def _paint_compact(self, p: QPainter, o: ChampionOption, y: float, hovered: bool = False) -> None:
        t, h, w = self.theme, self.ROW_H - 1, self.width()
        self._face(p, o, y, 26)
        name_x, rate_w, delta_w = 36, 58, 58
        main = "accent" if o.recommended else "ink-2" if o.source == "teammate" else "ink"
        tag, tag_color = self.row_caption(o, hovered)
        tag_font = t.font("small", 11)
        tag_w = QFontMetrics(tag_font).horizontalAdvance(tag) + 8
        p.setFont(t.font("cell"))
        p.setPen(t.color(main))
        fm = QFontMetrics(p.font())
        name = fm.elidedText(o.name, Qt.ElideRight, max(40, int(w - name_x - rate_w - delta_w - tag_w)))
        p.drawText(QRectF(name_x, y, w, h), Qt.AlignVCenter | Qt.AlignLeft, name)
        p.setFont(tag_font)
        p.setPen(t.color(tag_color))
        p.drawText(QRectF(name_x + fm.horizontalAdvance(name) + 6, y + 1, tag_w, h), Qt.AlignVCenter | Qt.AlignLeft, tag)
        p.setFont(t.font("data"))
        p.setPen(t.color(main))
        p.drawText(QRectF(w - delta_w - rate_w, y, rate_w, h), Qt.AlignVCenter | Qt.AlignRight, f"{o.win_rate:.1%}")
        if o.source != "current":
            p.setFont(t.font("data", 13))
            p.setPen(t.delta_color(o.delta_pp))
            p.drawText(QRectF(w - delta_w, y, delta_w, h), Qt.AlignVCenter | Qt.AlignRight, f"{o.delta_pp:+.1f}%")
