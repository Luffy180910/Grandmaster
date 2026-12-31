"""云顶战斗可视化回放面板与弈子三装备/强化符文编辑器。"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from grandmaster.data.tft.model import Catalog
from grandmaster.engine.tft.battle_sim import ActiveTrait, BattlePrediction, BattleReplay, SimUnit
from grandmaster.engine.tft.board_infer import SlotMeta
from grandmaster.ui.icons import IconCache
from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.palette import BRANDS
from grandmaster.ui.widgets.basic import ElidedLabel, Segmented, button, combo_box, label, link_button
from grandmaster.ui.widgets.tft.sim_board import ReplayScrubber, SimBoardCanvas


def compact_combo(min_chars: int = 6) -> QComboBox:
    b = combo_box()
    b.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    b.setMinimumContentsLength(min_chars)
    return b

ROW_LABELS = {0: "前排", 1: "次前", 2: "次后", 3: "后排"}
SPEEDS: tuple[tuple[str, float], ...] = (("0.5x", 0.5), ("1x", 1.0), ("2x", 2.0))
AMBER = BRANDS["黄铜"]


class WarnTag(QLabel):
    """低置信槽位的直角琥珀色提醒标（随深浅外观自动换色）。"""

    def __init__(self, theme: Theme) -> None:
        super().__init__("待确认")
        self._theme = theme
        self.recolor()

    def recolor(self) -> None:
        fg = AMBER.dark if self._theme.mode == "dark" else AMBER.light
        self.setStyleSheet(f"color: {fg}; border: 1px solid {fg}; padding: 0 5px;")


class SimReplayPanel(QWidget):
    """8×7 棋盘画布 + 播放/暂停/步进/倍速/代表局切换 + 时间轴 + 关键战斗事件摘要。"""

    def __init__(
        self,
        theme: Theme,
        icons: IconCache | None,
        on_cell_clicked: Callable[[str, int, int], None],
        on_mode_requested: Callable[[str], None],
        on_cell_dragged: Callable[[str, int, int, str, int, int], None] | None = None,
        on_cell_right_clicked: Callable[[str, int, int, object], None] | None = None,
    ) -> None:
        super().__init__()
        self.theme = theme
        self._on_mode_requested = on_mode_requested
        self.replay: BattleReplay | None = None
        self.frame_index: int = 0
        self.playing: bool = False
        self.speed: float = 1.0

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick_play)

        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(6)

        # 顶部控制条（紧凑双行：第一行按钮与倍速/局型切换，第二行实时时钟，保证 1080 窄窗绝不撑宽）
        ctrl = QHBoxLayout()
        ctrl.setSpacing(10)
        self.btn_play = button("播放战斗", self.toggle_play)
        self.btn_reset = link_button("布阵", self.exit_replay)
        self.btn_prev = link_button("上一步", lambda: self.step_by(-3))
        self.btn_next = link_button("下一步", lambda: self.step_by(3))

        self.speed_tabs = Segmented([(k, k) for k, _ in SPEEDS], "1x")
        self.speed_tabs.changed.connect(self._set_speed)

        self.mode_tabs = Segmented(
            [("representative", "代表局"), ("team_a", "己方胜"), ("team_b", "敌方胜")],
            "representative",
        )
        self.mode_tabs.changed.connect(self._pick_mode)

        ctrl.addWidget(self.btn_play)
        ctrl.addWidget(self.btn_reset)
        ctrl.addWidget(self.btn_prev)
        ctrl.addWidget(self.btn_next)
        ctrl.addStretch(1)
        ctrl.addWidget(self.speed_tabs)
        ctrl.addSpacing(10)
        ctrl.addWidget(self.mode_tabs)
        col.addLayout(ctrl)

        self.clock_label = ElidedLabel("点击棋子直达改弈子、星级与三装备，拖拽挪位，右键快捷菜单")
        self.clock_label.setProperty("role", "mono")
        self.clock_label.setFixedHeight(20)
        col.addWidget(self.clock_label)

        # 8×7 棋盘画布 + 时间轴 + 最新关键事件（固定单行高度，播放时零版式抖动）
        self.canvas = SimBoardCanvas(theme, icons)
        self.canvas.cellClicked.connect(self._handle_canvas_click)
        self.canvas.cellDragged.connect(self._handle_canvas_drag)
        self.canvas.cellRightClicked.connect(self._handle_canvas_right_click)
        self._on_cell_clicked = on_cell_clicked
        self._on_cell_dragged = on_cell_dragged
        self._on_cell_right_clicked = on_cell_right_clicked
        col.addWidget(self.canvas)

        self.scrubber = ReplayScrubber(theme)
        self.scrubber.scrubbed.connect(self.seek_frame)
        col.addWidget(self.scrubber)

        self.event_label = ElidedLabel("")
        self.event_label.setProperty("role", "faint")
        self.event_label.setFixedHeight(20)
        col.addWidget(self.event_label)

    def _handle_canvas_click(self, side: str, row: int, col: int) -> None:
        if self.playing or self.canvas.in_replay_view:
            self.exit_replay()
        self._on_cell_clicked(side, row, col)

    def _handle_canvas_drag(self, ss: str, sr: int, sc: int, ds: str, dr: int, dc: int) -> None:
        if self.playing or self.canvas.in_replay_view:
            self.exit_replay()
        if self._on_cell_dragged is not None:
            self._on_cell_dragged(ss, sr, sc, ds, dr, dc)

    def _handle_canvas_right_click(self, side: str, row: int, col: int, pos: object) -> None:
        if self.playing or self.canvas.in_replay_view:
            self.exit_replay()
        if self._on_cell_right_clicked is not None:
            self._on_cell_right_clicked(side, row, col, pos)

    def set_boards(
        self,
        catalog: Catalog | None,
        team_a: list[SimUnit],
        team_b: list[SimUnit],
        meta_a: list[SlotMeta | None],
        meta_b: list[SlotMeta | None],
        selected: tuple[str, int] | None,
        target_cell: tuple[str, int, int] | None,
    ) -> None:
        self.stop()
        self.canvas.set_setup(catalog, team_a, team_b, meta_a, meta_b, selected, target_cell)

    def set_prediction_modes(self, pred: BattlePrediction | None) -> None:
        has_a = pred is not None and pred.seeds.team_a_win is not None
        has_b = pred is not None and pred.seeds.team_b_win is not None
        self.mode_tabs.buttons["team_a"].setEnabled(has_a)
        self.mode_tabs.buttons["team_b"].setEnabled(has_b)

    def set_replay(self, replay: BattleReplay | None, mode: str) -> None:
        was_in_replay = self.canvas.in_replay_view
        self.stop()
        self.replay = replay
        self.frame_index = 0
        self.mode_tabs.set_current(mode)
        self.btn_play.setEnabled(replay is not None and len(replay.frames) > 1)
        self.scrubber.set_state(replay, 0)
        self.canvas.set_replay_frame(replay, 0, active=was_in_replay)
        self._refresh_caption()

    def toggle_play(self) -> None:
        if not self.replay or len(self.replay.frames) <= 1:
            return
        if self.playing:
            self.stop()
            return
        if self.frame_index >= len(self.replay.frames) - 1:
            self.frame_index = 0
        self.playing = True
        self.btn_play.setText("暂停")
        self.canvas.set_replay_frame(self.replay, self.frame_index, active=True)
        self._restart_timer()
        self._refresh_caption()

    def stop(self) -> None:
        self.playing = False
        self._timer.stop()
        self.btn_play.setText("播放战斗")

    def exit_replay(self) -> None:
        self.stop()
        self.frame_index = 0
        self.canvas.set_replay_frame(self.replay, 0, active=False)
        self.scrubber.set_state(self.replay, 0)
        self._refresh_caption()

    def step_by(self, delta: int) -> None:
        if not self.replay or not self.replay.frames:
            return
        self.stop()
        idx = max(0, min(len(self.replay.frames) - 1, self.frame_index + delta))
        self.seek_frame(idx)

    def seek_frame(self, idx: int) -> None:
        if not self.replay or not self.replay.frames:
            return
        self.frame_index = max(0, min(len(self.replay.frames) - 1, idx))
        self.canvas.set_replay_frame(self.replay, self.frame_index, active=True)
        self.scrubber.set_state(self.replay, self.frame_index)
        self._refresh_caption()

    def _set_speed(self, key: str) -> None:
        self.speed = dict(SPEEDS).get(key, 1.0)
        if self.playing:
            self._restart_timer()

    def _pick_mode(self, mode: str) -> None:
        self._on_mode_requested(mode)

    def _restart_timer(self) -> None:
        # 默认 sample_ticks=2（每帧 66.7ms），按倍速调整定时器间隔
        interval_ms = max(20, round(67.0 / max(0.25, self.speed)))
        self._timer.start(interval_ms)

    def _tick_play(self) -> None:
        if not self.replay or not self.isVisible():
            self.stop()
            return
        if self.frame_index + 1 >= len(self.replay.frames):
            self.frame_index = len(self.replay.frames) - 1
            self.canvas.set_replay_frame(self.replay, self.frame_index, active=True)
            self.scrubber.set_state(self.replay, self.frame_index)
            self.stop()
            self._refresh_caption()
            return
        self.frame_index += 1
        self.canvas.set_replay_frame(self.replay, self.frame_index, active=True)
        self.scrubber.set_state(self.replay, self.frame_index)
        self._refresh_caption()

    def hideEvent(self, event) -> None:
        self.stop()
        super().hideEvent(event)

    def _refresh_caption(self) -> None:
        rep = self.replay
        if rep is None or not rep.frames:
            self.clock_label.setText("添加双方弈子后即可播放单局战斗过程")
            self.event_label.setText("")
            return
        if not self.canvas.in_replay_view:
            win_txt = {"team_a": "己方胜", "team_b": "敌方胜"}.get(rep.winner, "平局")
            self.clock_label.setText(f"布阵模式 · 推演 {rep.duration_s:.1f} 秒（{win_txt}）· 点击棋子快改，拖拽换位，右键菜单")
            self.event_label.setText(self._format_events(rep, rep.total_ticks, limit=4))
            return

        fr = rep.frames[self.frame_index]
        metas = {m.uid: m for m in rep.units}
        alive_a = sum(1 for u in fr.units if u.alive and metas.get(u.uid) and metas[u.uid].team == "a")
        alive_b = sum(1 for u in fr.units if u.alive and metas.get(u.uid) and metas[u.uid].team == "b")
        ot = " · 加时" if fr.overtime else ""
        self.clock_label.setText(f"{fr.time_s:04.1f} / {rep.duration_s:04.1f} 秒{ot} · 存活 己方 {alive_a} : {alive_b} 敌方")
        self.event_label.setText(self._format_events(rep, fr.tick, limit=3))

    @staticmethod
    def _format_events(rep: BattleReplay, up_to_tick: int, limit: int = 3) -> str:
        names = {m.uid: f"{'己' if m.team == 'a' else '敌'}·{m.name}" for m in rep.units}
        past = [ev for ev in rep.key_events if ev.tick <= up_to_tick]
        if not past:
            return "战斗刚刚打响，双方正在接敌走位。"
        parts: list[str] = []
        for ev in past[-limit:]:
            actor = names.get(ev.actor_uid, "")
            target = names.get(ev.target_uid, "") if ev.target_uid is not None else ""
            if ev.kind == "cast":
                parts.append(f"{ev.time_s:.1f}秒 {actor} 施放技能")
            elif ev.kind == "kill":
                parts.append(f"{ev.time_s:.1f}秒 {actor} 击败 {target}")
            elif ev.kind == "transform":
                parts.append(f"{ev.time_s:.1f}秒 {actor} 触发变身狂暴")
            elif ev.kind == "overtime":
                parts.append(f"{ev.time_s:.1f}秒 进入加时加速")
        return "关键节点：" + "  ·  ".join(parts)


def format_active_traits(traits: tuple[ActiveTrait, ...]) -> str:
    if not traits:
        return "未激活羁绊"
    return " · ".join(f"{t.count}{t.name}" for t in traits[:6])


def build_unit_inspector(
    theme: Theme,
    catalog: Catalog,
    side: str,
    idx: int,
    unit: SimUnit,
    meta: SlotMeta | None,
    *,
    on_unit: Callable[[str, int, str], None],
    on_star_set: Callable[[str, int, int], None],
    on_row: Callable[[str, int], None],
    on_items: Callable[[str, int, tuple[str, ...]], None],
    on_duplicate: Callable[[str, int], None],
    on_confirm: Callable[[str, int, str], None],
    on_remove: Callable[[str, int], None],
) -> QWidget:
    """单个选中弈子的直达快编条：原地换弈子、1/2/3 星直选、三装备与低置信 Top-3 快捷修正。"""
    w = QWidget()
    outer = QVBoxLayout(w)
    outer.setContentsMargins(0, 4, 0, 4)
    outer.setSpacing(6)

    head = QHBoxLayout()
    head.setSpacing(8)
    if meta is not None and not meta.confident:
        head.addWidget(WarnTag(theme))
    head.addWidget(label("己方" if side == "a" else "敌方", "kicker"))

    unit_box = compact_combo(7)
    for cu in sorted(catalog.units.values(), key=lambda x: (x.cost, x.name)):
        unit_box.addItem(f"{cu.cost}费 {cu.name}", cu.id)
    cur_u = unit_box.findData(unit.unit_id)
    if cur_u >= 0:
        unit_box.setCurrentIndex(cur_u)
    unit_box.currentIndexChanged.connect(lambda *_: on_unit(side, idx, str(unit_box.currentData())))
    head.addWidget(unit_box, 1)

    star_tabs = Segmented([("1", "1星"), ("2", "2星"), ("3", "3星")], str(unit.star))
    star_tabs.changed.connect(lambda raw: on_star_set(side, idx, int(raw)))
    head.addWidget(star_tabs)

    head.addWidget(label(f"{ROW_LABELS.get(unit.row, f'第{unit.row + 1}排')}·{unit.col + 1}列", "mono"))
    head.addWidget(link_button("换排", lambda: on_row(side, idx)))
    head.addWidget(link_button("复制", lambda: on_duplicate(side, idx)))
    head.addWidget(link_button("移除", lambda: on_remove(side, idx)))
    outer.addLayout(head)

    gear_row = QHBoxLayout()
    gear_row.setSpacing(6)
    gear_row.addWidget(label("三件装备", "faint"))
    equipable = sorted(
        (it for it in catalog.items.values() if it.kind in (2, 3, 5, 6)),
        key=lambda x: (x.kind, x.name),
    )
    boxes = []
    for slot_i in range(3):
        b = compact_combo(6)
        b.addItem("无装备", "")
        for it in equipable:
            prefix = {2: "", 3: "光明·", 5: "纹章·", 6: "神器·"}.get(it.kind, "")
            b.addItem(f"{prefix}{it.name}", it.id)
        cur_id = unit.items[slot_i] if slot_i < len(unit.items) else ""
        pos = b.findData(cur_id)
        if pos >= 0:
            b.setCurrentIndex(pos)
        boxes.append(b)
        gear_row.addWidget(b, 1)

    def emit_items() -> None:
        on_items(side, idx, tuple(str(b.currentData()) for b in boxes if b.currentData()))

    for b in boxes:
        b.currentIndexChanged.connect(lambda *_: emit_items())
    if unit.items:
        gear_row.addWidget(link_button("清空", lambda: on_items(side, idx, ())))
    outer.addLayout(gear_row)

    if meta is not None and not meta.confident:
        fix = QHBoxLayout()
        fix.setSpacing(8)
        fix.addWidget(label("候选修正", "faint"))
        for cid, _sc in meta.candidates[:3]:
            cu = catalog.unit(cid)
            fix.addWidget(button(cu.name if cu else cid, lambda uid=cid: on_confirm(side, idx, uid)))
        fix.addWidget(link_button("确认当前", lambda: on_confirm(side, idx, unit.unit_id)))
        fix.addStretch(1)
        outer.addLayout(fix)
    return w


def build_augment_bar(
    catalog: Catalog,
    side: str,
    selected_augments: list[str],
    on_changed: Callable[[str, list[str]], None],
) -> QHBoxLayout:
    """单边最多 3 个强化符文选择栏。"""
    row = QHBoxLayout()
    row.setSpacing(6)
    row.addWidget(label("强化符文", "faint"))
    all_augs = sorted(catalog.augments.values(), key=lambda a: (a.tier, a.name))
    boxes = []
    for i in range(3):
        b = compact_combo(6)
        b.addItem("无符文", "")
        for a in all_augs:
            b.addItem(f"{a.tier_label}·{a.name}", a.id)
        cur = selected_augments[i] if i < len(selected_augments) else ""
        pos = b.findData(cur)
        if pos >= 0:
            b.setCurrentIndex(pos)
        boxes.append(b)
        row.addWidget(b, 1)

    def apply_augs() -> None:
        picked = [str(b.currentData()) for b in boxes if b.currentData()]
        on_changed(side, picked)

    for b in boxes:
        b.currentIndexChanged.connect(lambda *_: apply_augs())
    return row
