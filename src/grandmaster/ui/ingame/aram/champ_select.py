"""选人时放在客户端旁边的面板：现在的英雄、替补席和队友谁胜率高，点替补席的一行直接换；下面是队友最近的战绩。"""

from __future__ import annotations

from typing import Callable

from grandmaster.engine.aram import ChampSelectAdvice
from grandmaster.geometry import Rect
from grandmaster.services.aram.bench import Try
from grandmaster.ui.icons import IconCache
from grandmaster.ui.ingame.panel import GAP, HudPanel, beside_rect
from grandmaster.ui.ingame.passthrough import locate
from grandmaster.ui.theme import Theme
from grandmaster.ui.widgets.aram.champions import ChampionBars, relevant_swap, swap_note_text
from grandmaster.ui.widgets.aram.players import PlayerLine, PlayerList
from grandmaster.ui.widgets.aram.wording import reroll_text


class ChampSelectPanel(HudPanel):
    WIDTH = 312  # 1920 宽的屏幕上，1280 宽的客户端居中时，旁边正好放得下

    def __init__(self, theme: Theme, icons: IconCache | None = None) -> None:
        super().__init__(theme, interactive=True)  # 放开鼠标点击，同时保持 WindowDoesNotAcceptFocus 不抢客户端焦点
        self.title.setText("选人建议")
        self.verdict = self._label("row-title", "ink")
        self.bars = ChampionBars(theme, icons, compact=True)
        self.swap_note = self._label("small", "fig-cap-ink")
        self.swap_note.hide()
        self.note = self._label("small", "ink-2")
        self.mates_title = self._label("chrome", "fig-cap-ink", wrap=False)
        self.mates_title.setText("队友最近的战绩")
        self.mates_title.setContentsMargins(0, 8, 0, 0)
        self.mates = PlayerList(theme, icons)
        for w in (self.verdict, self.bars, self.swap_note, self.note, self.mates_title, self.mates):
            self.lay.addWidget(w)
        self.lay.insertSpacing(2, 2)  # 结论和下面第一条线之间
        self.set_mates([])

    def set_advice(
        self, advice: ChampSelectAdvice | None, swap: Try | None = None, name: Callable[[int], str] = str
    ) -> bool:
        if advice is None or advice.current is None:
            return False
        self.verdict.setText(advice.summary)
        rows = [advice.current] + list(advice.bench) + list(advice.teammates)
        self.bars.set_options(rows)
        if advice.reroll_gain_pp is not None:
            self.note.setText(reroll_text(advice))
            self.note.show()
        else:
            self.note.hide()
        self.set_swap(swap, name)
        return True

    def set_swap(self, swap: Try | None, name: Callable[[int], str] = str) -> None:
        swap = relevant_swap(swap, self.bars.options)
        self.bars.set_swap(swap)
        has_bench = any(o.source == "bench" for o in self.bars.options)
        text = swap_note_text(swap, name, has_bench=has_bench)
        self.swap_note.setText(text)
        self.swap_note.setVisible(bool(text))
        self.adjustSize()

    def set_mates(self, lines: list[PlayerLine]) -> None:
        self.mates.set_lines(lines)
        for w in (self.mates_title, self.mates):
            w.setHidden(not lines)

    def place(self, client: Rect, side: str) -> None:
        window, screen = locate(client)
        self.setGeometry(beside_rect(window, screen, self.fitted(), side, 0.16, GAP))
