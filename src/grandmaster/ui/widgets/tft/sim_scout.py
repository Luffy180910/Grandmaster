"""云顶对局预测页的潜在 3 对手侦查槽位管理与控制条。

4 阶段以后可连续记录 3 名潜在下回合对手（手动编排或经路飞 F7「识盘 · 敌方」自动顺序填入），
切换查看各自胜率，并支持一键对全部已侦查对手做综合期望胜率站位寻优。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from PySide6.QtWidgets import QHBoxLayout, QWidget

from grandmaster.engine.tft.battle_sim import BattlePrediction, SimBoard, SimUnit
from grandmaster.engine.tft.board_infer import SlotMeta
from grandmaster.ui.theme import Theme
from grandmaster.ui.widgets.basic import ElidedLabel, Segmented, button, label, link_button

SLOT_NAMES: tuple[str, ...] = ("对手一", "对手二", "对手三")


@dataclass
class ScoutSlot:
    name: str
    units: list[SimUnit] = field(default_factory=list)
    augments: list[str] = field(default_factory=list)
    meta: list[SlotMeta | None] = field(default_factory=list)
    win_rate: float | None = None

    def board(self) -> SimBoard:
        return SimBoard(tuple(self.units), tuple(self.augments))

    def clear(self) -> None:
        self.units.clear()
        self.augments.clear()
        self.meta.clear()
        self.win_rate = None


class ScoutPool:
    """3 个潜在对手槽位的纯状态容器，始终保持其中一个槽位为当前活动敌方。"""

    def __init__(self) -> None:
        self.slots: tuple[ScoutSlot, ...] = tuple(ScoutSlot(name) for name in SLOT_NAMES)
        self.active: int = 0

    @property
    def current(self) -> ScoutSlot:
        return self.slots[self.active]

    def pick_next_target(self) -> int:
        """路飞一键「识盘 · 敌方」选槽：优先选第一个空槽；全满时循环切到下一个槽位。"""
        for i, s in enumerate(self.slots):
            if not s.units:
                return i
        return (self.active + 1) % len(self.slots)

    def filled_boards(self) -> list[tuple[int, str, SimBoard]]:
        return [(i, s.name, s.board()) for i, s in enumerate(self.slots) if s.units]

    def apply_pool_predictions(self, results: list[tuple[int, BattlePrediction]]) -> None:
        for idx, pred in results:
            if 0 <= idx < len(self.slots):
                self.slots[idx].win_rate = pred.win_rate

    def clear_win_rates(self) -> None:
        for s in self.slots:
            s.win_rate = None

    def clear_all(self) -> None:
        for s in self.slots:
            s.clear()
        self.active = 0

    def apply_enemy_scan(self, target: str, units: list[SimUnit], metas: list[SlotMeta | None]) -> str:
        """根据 target（enemy / enemy_next / enemy:idx）把识别出的敌方棋盘填入对应槽位，返回槽位名。"""
        if target == "enemy_next":
            self.active = self.pick_next_target()
        elif target.startswith("enemy:") and target[6:].isdigit():
            idx = int(target[6:])
            if 0 <= idx < len(self.slots):
                self.active = idx
        self.current.units = list(units)
        self.current.meta = list(metas)
        self.current.win_rate = None
        return self.current.name


class SimScoutBar(QWidget):
    """3 槽位切换栏 + 一键扫入空槽 + 多对手综合均胜摘要。"""

    def __init__(
        self,
        theme: Theme,
        *,
        on_select: Callable[[int], None],
        on_scan_next: Callable[[], None],
        on_clear_slot: Callable[[], None],
    ) -> None:
        super().__init__()
        self._on_select = on_select
        self._suppress = False

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(label("潜在对手", "kicker"))

        self.tabs = Segmented([(str(i), name) for i, name in enumerate(SLOT_NAMES)], "0")
        self.tabs.changed.connect(self._handle_tab)
        row.addWidget(self.tabs)

        self.btn_scan_next = button("扫入下一槽", on_scan_next)
        self.btn_clear = link_button("清空本槽", on_clear_slot)
        row.addWidget(self.btn_scan_next)
        row.addWidget(self.btn_clear)
        row.addStretch(1)

        self.summary_lbl = ElidedLabel("")
        self.summary_lbl.setProperty("role", "faint")
        row.addWidget(self.summary_lbl)

    def _handle_tab(self, raw: str) -> None:
        if not self._suppress:
            self._on_select(int(raw))

    def sync(self, pool: ScoutPool) -> None:
        self._suppress = True
        self.tabs.set_current(str(pool.active))
        for i, slot in enumerate(pool.slots):
            btn = self.tabs.buttons[str(i)]
            if not slot.units:
                btn.setText(f"{slot.name}·空")
            elif slot.win_rate is not None:
                btn.setText(f"{slot.name} {slot.win_rate:.0%}")
            else:
                btn.setText(f"{slot.name} {len(slot.units)}人")
        self._suppress = False

        filled = [s for s in pool.slots if s.units]
        rated = [s.win_rate for s in filled if s.win_rate is not None]
        if len(filled) >= 2 and rated:
            avg = sum(rated) / len(rated)
            self.summary_lbl.setText(f"已侦查 {len(filled)} 家 · 均胜 {avg:.1%}（站位寻优将综合全部已侦查对手）")
        elif len(filled) >= 2:
            self.summary_lbl.setText(f"已侦查 {len(filled)} 家（站位寻优将综合全部已侦查对手）")
        else:
            self.summary_lbl.setText("可存 3 名潜在对手，支持多对手综合站位寻优")
