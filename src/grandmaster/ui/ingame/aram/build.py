"""游戏里的出装面板：开局先买什么，一排推荐六件，下面一行后续可换的装备和对面阵容。"""

from __future__ import annotations

from grandmaster.engine.aram.items import BuildAdvice
from grandmaster.geometry import Rect
from grandmaster.ui.icons import IconCache
from grandmaster.ui.ingame.panel import HudPanel, inside_rect
from grandmaster.ui.ingame.passthrough import locate
from grandmaster.ui.theme import Theme
from grandmaster.ui.widgets.aram.builds import BuildStrip


class BuildPanel(HudPanel):
    WIDTH = 330

    def __init__(self, theme: Theme, icons: IconCache | None, hotkey: str) -> None:
        super().__init__(theme)
        self.icons = icons
        self.first = self._label("row-title", "accent")
        self.first.hide()
        self.lay.addWidget(self.first)
        self.strip = BuildStrip(theme, icons, size=36, names=False)
        self.lay.addWidget(self.strip)
        self.names = self._label("small", "ink-2")
        self.lay.addWidget(self.names)
        self.extra = self._label("note", "ink")
        self.lay.addWidget(self.extra)
        self.footer = self._label("micro", "fig-cap-ink", wrap=False)
        self.footer.setText(f"[{hotkey.upper()}] 显示或隐藏")
        self.lay.addWidget(self.footer)
        for w in (self.first, self.names, self.extra):
            w.break_after = "、→"  # 装备名不拆成两行

    def set_advice(self, advice: BuildAdvice | None, champion_name: str) -> bool:
        if advice is None or not advice.routes:
            return False
        active = advice.routes[advice.route_index]
        self.title.setText(f"{champion_name}出装 · {active.archetype}" if active.archetype else f"{champion_name}出装")
        core = len(active.items)
        self.strip.set_items(advice.full_build, core=core)
        self.names.setText(" → ".join(i.name for i in advice.full_build))
        lines = [h for h in advice.hints if not h.startswith("命运之武器首件")]
        if advice.skills is not None:
            lines.append(advice.skills.text)
        if advice.enemy is not None:
            counters = [o for o in advice.next_items if o.reason.startswith("优先补")][:2]
            extra_why = (
                " · " + " / ".join(f"{c.name}（{c.reason.removeprefix('优先补：')}）" for c in counters)
                if counters
                else ""
            )
            lines.append(f"{advice.enemy.label}{extra_why}")
        if advice.destiny:
            d = advice.destiny[0]
            wr = "" if d.win_rate is None else f" {d.win_rate:.1%}"
            lines.append(f"命运之武器首件：{d.name}{wr}")
        later = [o.name for o in advice.next_items if o.item_id not in {i.item_id for i in advice.full_build}][:3]
        if later:
            lines.append("备选：" + " / ".join(later))
        self.extra.setText("\n".join(lines))
        self.extra.setVisible(bool(lines))
        self.adjustSize()
        return True

    def set_first(self, names: list[str]) -> None:
        """开局先买的几个配件；不是开局时给空的。"""
        self.first.setText("开局先买 " + "、".join(names) if names else "")
        self.first.setHidden(not names)

    def place(self, game: Rect) -> None:
        self.setGeometry(inside_rect(locate(game)[0], self.fitted(), 0.26, 16))
