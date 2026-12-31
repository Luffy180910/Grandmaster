"""云顶对局预测页的装备乘区、前排 EHP 与团队功能闭环体检面板。

遵循 Paper Terminal 设计：纯纸墨直角、1px 细边框、无圆角投影；齐全用墨色，待补用黄铜提醒色。
"""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from grandmaster.engine.tft.board_audit import BoardAudit, ClosureCheck, UnitAudit
from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.palette import BRANDS
from grandmaster.ui.widgets.basic import ElidedLabel, clear_layout, label
from grandmaster.ui.widgets.prose import fold

AMBER = BRANDS["黄铜"]


class _ClosureBadge(QLabel):
    """一项团队闭环检查的直角状态标：齐全用墨色框，缺失或偏弱用黄铜框。"""

    def __init__(self, theme: Theme, check: ClosureCheck) -> None:
        tag = "齐" if check.status == "ok" else "待补"
        super().__init__(f"{check.title} · {tag}")
        self._theme = theme
        self._ok = check.status == "ok"
        tip = f"{check.summary}\n{check.detail}".strip() if check.detail else check.summary
        self.setToolTip(fold(tip, theme.font("note")))
        self.recolor()

    def recolor(self) -> None:
        t = self._theme
        if self._ok:
            fg = t.css("ink")
            bd = t.css("line")
        else:
            fg = AMBER.dark if t.mode == "dark" else AMBER.light
            bd = fg
        self.setStyleSheet(f"{t.font_css('micro')} color: {fg}; border: 1px solid {bd}; padding: 1px 6px;")


class SimAuditPanel(QWidget):
    """展示己方最小战斗闭环（主坦/主C/破抗/重伤）与核心弈子乘区/EHP 明细。"""

    def __init__(self, theme: Theme) -> None:
        super().__init__()
        self._theme = theme
        self.latest: BoardAudit | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 2, 0, 2)
        outer.setSpacing(4)

        self._top = QHBoxLayout()
        self._top.setSpacing(8)
        self._top.addWidget(label("闭环体检", "kicker"))
        self._badges = QHBoxLayout()
        self._badges.setContentsMargins(0, 0, 0, 0)
        self._badges.setSpacing(6)
        self._top.addLayout(self._badges)
        self.summary_lbl = ElidedLabel("")
        self.summary_lbl.setProperty("role", "muted")
        self._top.addWidget(self.summary_lbl, 1)
        outer.addLayout(self._top)

        self.carry_lbl = ElidedLabel("")
        self.carry_lbl.setProperty("role", "mono")
        self.carry_lbl.setFixedHeight(19)
        outer.addWidget(self.carry_lbl)

        self.tank_lbl = ElidedLabel("")
        self.tank_lbl.setProperty("role", "mono")
        self.tank_lbl.setFixedHeight(19)
        outer.addWidget(self.tank_lbl)

        self.focus_lbl = ElidedLabel("")
        self.focus_lbl.setProperty("role", "faint")
        self.focus_lbl.setFixedHeight(18)
        self.focus_lbl.hide()
        outer.addWidget(self.focus_lbl)

    def set_audit(self, audit: BoardAudit, selected_ally_idx: int | None = None) -> None:
        self.latest = audit
        clear_layout(self._badges)
        for chk in audit.checks:
            self._badges.addWidget(_ClosureBadge(self._theme, chk))
        self.summary_lbl.setText(audit.summary)

        if audit.primary_carry is not None:
            self.carry_lbl.setText(_format_unit_line("主 C", audit.primary_carry))
            self.carry_lbl.show()
        else:
            self.carry_lbl.hide()

        if audit.primary_tank is not None:
            self.tank_lbl.setText(_format_unit_line("主坦", audit.primary_tank))
            self.tank_lbl.show()
        else:
            self.tank_lbl.setText("主坦  尚未放置专职前排")
            self.tank_lbl.setVisible(bool(audit.units))

        picked = next((u for u in audit.units if u.index == selected_ally_idx), None) if selected_ally_idx is not None else None
        if picked is not None and picked not in (audit.primary_carry, audit.primary_tank):
            self.focus_lbl.setText(_format_unit_line("选中", picked))
            self.focus_lbl.show()
        else:
            self.focus_lbl.hide()


def _format_unit_line(tag: str, ua: UnitAudit) -> str:
    return f"{tag}  {ua.star}★ {ua.name} · {ua.headline}  {ua.detail}"
