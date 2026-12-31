"""云顶 8×7 纸墨直角棋盘与时间轴控件：兼具备战点选挪位与 30Hz 帧级战斗过程可视化回放。"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from grandmaster.data.tft.model import Catalog
from grandmaster.engine.tft.battle_sim import BattleReplay, ReplayFrame, ReplayUnitMeta, ReplayUnitState, SimUnit
from grandmaster.engine.tft.board_infer import SlotMeta
from grandmaster.ui.icons import IconCache
from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.shapes import block, fill, frame, paint_pips
from grandmaster.ui.widgets.icons import IconWidget, paint_icon
from grandmaster.ui.widgets.tft.units import FACE_ZOOM, short_name

BOARD_ROWS, BOARD_COLS = 8, 7


def global_to_local(y: int, x: int) -> tuple[str, int, int]:
    """8×7 全局格坐标 → ``(side, local_row, local_col)``（与 sim-core 180° 镜像一致）。"""
    if y >= 4:
        return "a", y - 4, x
    return "b", 3 - y, 6 - x


def local_to_global(side: str, row: int, col: int) -> tuple[int, int]:
    if side == "a":
        return 4 + row, col
    return 3 - row, 6 - col


def hex_distance(y1: int, x1: int, y2: int, x2: int) -> int:
    """与 sim-core/src/hex.rs 完全一致的 even-r 六角格距离。"""
    q1 = x1 - ((y1 + (y1 & 1)) >> 1)
    q2 = x2 - ((y2 + (y2 & 1)) >> 1)
    dq = q1 - q2
    dr = y1 - y2
    ds = (-q1 - y1) - (-q2 - y2)
    return max(abs(dq), abs(dr), abs(ds))


class SimBoardCanvas(IconWidget):
    """Paper Terminal 交错直角方格棋盘（even-r 六邻接同构，全部直角细线）。

    - 布阵态（``playing=False`` 且 ``frame_index == 0``）：点击棋子选中，再点同阵营任意格即可挪位或互换；
      点空格可指定新弈子落点。
    - 回放态（正在播放或拖动到战斗帧）：按插值坐标平滑渲染移动、血条/护盾/蓝条、普攻弹道、技能连线与范围高亮。
    """

    cellClicked = Signal(str, int, int)  # side("a"|"b"), local_row(0..3), local_col(0..6)
    cellDragged = Signal(str, int, int, str, int, int)  # src(side,r,c), dst(side,r,c)
    cellRightClicked = Signal(str, int, int, object)  # side, local_row, local_col, global QPoint

    LEFT_LABEL_W = 36
    CELL_H = 44
    ROW_GAP = 3
    MID_GAP = 10
    BOARD_H = BOARD_ROWS * CELL_H + (BOARD_ROWS - 1) * ROW_GAP + MID_GAP + 8

    def __init__(self, theme: Theme, icons: IconCache | None) -> None:
        super().__init__(theme, icons)
        self.catalog: Catalog | None = None
        self.team_a: list[SimUnit] = []
        self.team_b: list[SimUnit] = []
        self.meta_a: list[SlotMeta | None] = []
        self.meta_b: list[SlotMeta | None] = []
        self.selected: tuple[str, int] | None = None  # (side, unit_index)
        self.target_cell: tuple[str, int, int] | None = None  # 选中的空落点格
        self.replay: BattleReplay | None = None
        self.frame_index: int = 0
        self.in_replay_view: bool = False
        self._hover_global: tuple[int, int] | None = None
        self._press_global: tuple[int, int] | None = None
        self._press_pos: QPointF | None = None
        self._dragging: bool = False

        self.setFixedHeight(self.BOARD_H)
        self.setMinimumWidth(460)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)

    def set_setup(
        self, catalog: Catalog | None, team_a: list[SimUnit], team_b: list[SimUnit],
        meta_a: list[SlotMeta | None], meta_b: list[SlotMeta | None],
        selected: tuple[str, int] | None, target_cell: tuple[str, int, int] | None = None,
    ) -> None:
        self.catalog, self.selected, self.target_cell = catalog, selected, target_cell
        self.team_a, self.team_b, self.meta_a, self.meta_b = list(team_a), list(team_b), list(meta_a), list(meta_b)
        self.update()

    def set_replay_frame(self, replay: BattleReplay | None, frame_index: int, active: bool) -> None:
        self.replay = replay
        self.frame_index = max(0, min(frame_index, len(replay.frames) - 1)) if (replay and replay.frames) else 0
        self.in_replay_view = bool(active and replay and replay.frames)
        self.update()

    # ------------------------------------------------------------------ 坐标几何（even-r 交错直角方格）
    def _metrics(self) -> tuple[float, float]:
        avail = max(420.0, float(self.width() - self.LEFT_LABEL_W - 4))
        # 7 列 + 偶数行右移 0.5 列 = 7.5 列总宽
        step_x = min(84.0, avail / 7.5)
        cell_w = step_x - 3.0
        return cell_w, step_x

    def cell_rect(self, y: int, x: int) -> QRectF:
        cell_w, step_x = self._metrics()
        stagger = (step_x * 0.5) if (y % 2 == 0) else 0.0
        px = self.LEFT_LABEL_W + stagger + x * step_x
        py = 4.0 + y * (self.CELL_H + self.ROW_GAP) + (self.MID_GAP if y >= 4 else 0.0)
        return QRectF(round(px), round(py), round(cell_w), self.CELL_H)

    def _hit_cell(self, pos: QPointF) -> tuple[int, int] | None:
        for y in range(BOARD_ROWS):
            for x in range(BOARD_COLS):
                if self.cell_rect(y, x).contains(pos):
                    return y, x
        return None

    def _has_unit_at(self, y: int, x: int) -> bool:
        side, r, c = global_to_local(y, x)
        roster = self.team_a if side == "a" else self.team_b
        return any((u.row, u.col) == (r, c) for u in roster)

    # ------------------------------------------------------------------ 交互
    def mouseMoveEvent(self, event) -> None:
        hit = self._hit_cell(event.position())
        if (not self.in_replay_view and (event.buttons() & Qt.LeftButton)
                and self._press_global is not None and self._press_pos is not None
                and not self._dragging and self._has_unit_at(*self._press_global)):
            delta = event.position() - self._press_pos
            if delta.x() ** 2 + delta.y() ** 2 >= 36.0:
                self._dragging = True
                self.setCursor(Qt.ClosedHandCursor)
                self.update()
        if hit != self._hover_global:
            self._hover_global = hit
            self.update()
        self.setToolTip("" if self._dragging else (self._tip_for(hit) if hit is not None else ""))

    def leaveEvent(self, event) -> None:
        self._hover_global = None
        self.update()

    def mousePressEvent(self, event) -> None:
        hit = self._hit_cell(event.position())
        if event.button() == Qt.RightButton:
            if hit is not None:
                side, r, c = global_to_local(*hit)
                self.cellRightClicked.emit(side, r, c, event.globalPosition().toPoint())
            return
        if event.button() == Qt.LeftButton:
            self._press_global = hit
            self._press_pos = event.position()
            self._dragging = False

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.LeftButton or self._press_global is None:
            return
        src, was_drag = self._press_global, self._dragging
        self._press_global = self._press_pos = None
        self._dragging = False
        self.setCursor(Qt.PointingHandCursor)
        dst = self._hit_cell(event.position())
        if was_drag and dst is not None and dst != src:
            self.cellDragged.emit(*global_to_local(*src), *global_to_local(*dst))
        elif not was_drag and dst is not None:
            self.cellClicked.emit(*global_to_local(*dst))
        self.update()

    def _tip_for(self, cell: tuple[int, int]) -> str:
        if self.catalog is None:
            return ""
        y, x = cell
        if self.in_replay_view and self.replay and self.replay.frames:
            fr = self.replay.frames[self.frame_index]
            metas = {m.uid: m for m in self.replay.units}
            for st in fr.units:
                if st.alive and (st.y, st.x) == (y, x) and st.uid in metas:
                    m = metas[st.uid]
                    side_txt = "己方" if m.team == "a" else "敌方"
                    gear = "、".join(it.name if (it := self.catalog.item(i)) else i for i in m.items) or "无装备"
                    sh = f" + 护盾 {st.shield:.0f}" if st.shield >= 1 else ""
                    return f"{side_txt} · {m.name} {m.star}星\n生命 {st.hp:.0f}/{st.max_hp:.0f}{sh} · 法力 {st.mana:.0f}/{st.mana_max:.0f}\n装备：{gear}"
        side, r, c = global_to_local(y, x)
        roster = self.team_a if side == "a" else self.team_b
        for u in roster:
            if (u.row, u.col) == (r, c):
                found = self.catalog.unit(u.unit_id)
                uname = found.name if found else u.unit_id
                gear = "、".join(it.name if (it := self.catalog.item(i)) else i for i in u.items) or "无装备"
                return f"{'己方' if side == 'a' else '敌方'} · {uname} {u.star}星（第{r + 1}排·第{c + 1}列）\n装备：{gear}\n点击选中快速修改 · 拖拽挪位或互换 · 右键快捷菜单"
        return f"{'己方' if side == 'a' else '敌方'}空位（第{r + 1}排·第{c + 1}列）\n点击可直接放置弈子或移入已选弈子"

    # ------------------------------------------------------------------ 绘制
    def paintEvent(self, event) -> None:
        t = self.theme
        p = QPainter(self)
        _, step_x = self._metrics()
        board_right = self.LEFT_LABEL_W + step_x * 7.5

        # 1) 排号标签与中场楚河汉界分界线
        p.setFont(t.font("micro"))
        p.setPen(t.color("fig-cap-ink"))
        for y in range(BOARD_ROWS):
            r = self.cell_rect(y, 0)
            tag = f"敌{4 - y}" if y < 4 else f"己{y - 3}"
            p.drawText(QRectF(0, r.y(), self.LEFT_LABEL_W - 6, r.height()), Qt.AlignRight | Qt.AlignVCenter, tag)
        mid_y = self.cell_rect(3, 0).bottom() + self.MID_GAP * 0.5
        fill(p, self.LEFT_LABEL_W, round(mid_y), round(board_right - self.LEFT_LABEL_W), 1, t.color("line"))

        # 2) 56 个直角棋盘空位底格
        drag_side = global_to_local(*self._press_global)[0] if (self._dragging and self._press_global) else None
        for y in range(BOARD_ROWS):
            for x in range(BOARD_COLS):
                box = self.cell_rect(y, x)
                hovered = self._hover_global == (y, x)
                side, lr, lc = global_to_local(y, x)
                drag_dst = hovered and drag_side == side and self._press_global != (y, x)
                if hovered:
                    p.fillRect(box, t.color("hover-row"))
                is_target = not self.in_replay_view and self.target_cell == (side, lr, lc)
                bcol = "accent" if drag_dst else ("ink-3" if (hovered or is_target) else "line-soft")
                frame(p, box, t.color(bcol))

        # 3) 按当前模式渲染静态布阵或动态帧快照
        if self.in_replay_view and self.replay and self.replay.frames:
            self._paint_replay_frame(p, self.replay, self.replay.frames[self.frame_index])
        else:
            self._paint_setup_units(p)
        p.end()

    def _paint_setup_units(self, p: QPainter) -> None:
        for side, roster, metas in (("b", self.team_b, self.meta_b), ("a", self.team_a, self.meta_a)):
            for idx, u in enumerate(roster):
                y, x = local_to_global(side, u.row, u.col)
                box = self.cell_rect(y, x)
                is_sel = self.selected == (side, idx)
                uncertain = idx < len(metas) and metas[idx] is not None and not metas[idx].confident
                found = self.catalog.unit(u.unit_id) if self.catalog else None
                name = found.name if found else u.unit_id
                icon_url = found.icon if found else ""
                mn_r = (float(found.stats.mana_start) / float(found.stats.mana_max)) if (found and (found.stats.mana_max or 0) > 0) else 0.0
                self._paint_unit_tile(
                    p, box, side=side, name=name, icon_url=icon_url, star=u.star, item_count=len(u.items),
                    hp_ratio=1.0, shield_ratio=0.0, mana_ratio=mn_r, highlight=is_sel, uncertain=uncertain,
                    status_tag="?" if uncertain else "",
                )

    def _paint_replay_frame(self, p: QPainter, replay: BattleReplay, fr: ReplayFrame) -> None:
        t = self.theme
        metas: dict[int, ReplayUnitMeta] = {m.uid: m for m in replay.units}
        centers: dict[int, QPointF] = {}
        boxes: dict[int, QRectF] = {}

        # 先画范围技能作用格（小范围画六邻接格，大范围/全屏只描命中的存活敌方格，保持棋盘干净）
        occupied_cells = {(st.y, st.x) for st in fr.units if st.alive}
        for cue in fr.cues:
            if cue.kind == "aoe" and cue.radius > 0:
                for y in range(BOARD_ROWS):
                    for x in range(BOARD_COLS):
                        if hex_distance(y, x, cue.y, cue.x) <= cue.radius:
                            if cue.radius <= 2 or (y, x) in occupied_cells:
                                cbox = self.cell_rect(y, x)
                                frame(p, cbox.adjusted(1, 1, -1, -1), t.color("accent"))

        for st in fr.units:
            meta = metas.get(st.uid)
            if meta is None:
                continue
            b0 = self.cell_rect(st.y, st.x)
            if not st.alive:
                frame(p, b0.adjusted(4, 4, -4, -4), t.color("line-soft"))
                p.setFont(t.font("micro"))
                p.setPen(t.color("ink-4"))
                p.drawText(b0, Qt.AlignCenter, f"× {short_name(meta.name)[:2]}")
                continue
            if (st.to_y, st.to_x) != (st.y, st.x) and st.move_progress > 0.0:
                b1, prog = self.cell_rect(st.to_y, st.to_x), max(0.0, min(1.0, st.move_progress))
                box = QRectF(b0.x() + (b1.x() - b0.x()) * prog, b0.y() + (b1.y() - b0.y()) * prog, b0.width(), b0.height())
            else:
                box = b0
            boxes[st.uid] = box
            centers[st.uid] = box.center()

        # 画存活棋子
        for st in fr.units:
            if not st.alive or st.uid not in boxes:
                continue
            meta = metas[st.uid]
            found = self.catalog.unit(meta.unit_id) if self.catalog else None
            icon_url = found.icon if found else ""
            hp_r = max(0.0, min(1.0, st.hp / max(1.0, st.max_hp)))
            sh_r = max(0.0, min(0.5, st.shield / max(1.0, st.max_hp)))
            mn_r = max(0.0, min(1.0, st.mana / max(1.0, st.mana_max))) if st.mana_max > 0 else 0.0
            tag = "晕" if (st.status_bits & 16) else ("隐" if (st.status_bits & 32) else ("灼" if (st.status_bits & 1) else ("破" if (st.status_bits & 12) else "")))
            self._paint_unit_tile(
                p, boxes[st.uid], side=meta.team, name=meta.name, icon_url=icon_url, star=meta.star,
                item_count=len(meta.items), hp_ratio=hp_r, shield_ratio=sh_r, mana_ratio=mn_r,
                highlight=(st.state == "cast"), uncertain=False, status_tag=tag,
            )

        # 画攻击弹道与技能指示线（最后叠在顶层，清晰显示集火目标）
        p.save()
        p.setRenderHint(QPainter.Antialiasing, True)
        for cue in fr.cues:
            if cue.dst_uid is None or cue.src_uid not in centers or cue.dst_uid not in centers:
                continue
            if cue.kind not in ("attack", "proj", "skill"):
                continue
            p0, p1 = centers[cue.src_uid], centers[cue.dst_uid]
            is_major = cue.kind == "skill" or cue.is_crit
            pen = QPen(t.color("accent" if is_major else "ink-3"), 1.5 if is_major else 1.0)
            if cue.kind == "proj":
                pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            p.drawLine(p0, p1)
            mid = QPointF((p0.x() + p1.x()) * 0.5, (p0.y() + p1.y()) * 0.5)
            block(p, mid.x() - 2, mid.y() - 2, 4, 4, t.color("accent" if is_major else "ink-2"))
        p.restore()

    def _paint_unit_tile(
        self, p: QPainter, box: QRectF, *, side: str, name: str, icon_url: str, star: int, item_count: int,
        hp_ratio: float, shield_ratio: float, mana_ratio: float, highlight: bool, uncertain: bool, status_tag: str,
    ) -> None:
        t = self.theme
        p.fillRect(box, t.color("bg-raised"))

        # 顶部 3px 血条 + 护盾条，紧接 2px 蓝条
        bar_w = max(10.0, box.width() - 6.0)
        bx, by = box.x() + 3.0, box.y() + 3.0
        fill(p, bx, by, bar_w, 3, t.color("line-soft"))
        hp_w = round(bar_w * hp_ratio)
        if hp_w > 0:
            fill(p, bx, by, hp_w, 3, t.color("ink" if side == "a" else "ink-2"))
        if shield_ratio > 0:
            sh_w = min(round(bar_w * shield_ratio), int(bar_w - hp_w))
            if sh_w > 0:
                fill(p, bx + hp_w, by, sh_w, 3, t.color("ink-3"))
        fill(p, bx, by + 4, bar_w, 2, t.color("line-soft"))
        mn_w = round(bar_w * mana_ratio)
        if mn_w > 0:
            fill(p, bx, by + 4, mn_w, 2, t.color("accent" if highlight else "ink-3"))

        # 左侧小方形头像 + 右侧短名与星级/装备点
        face_s = 24.0
        face_box = QRectF(bx, by + 8.0, face_s, face_s)
        paint_icon(p, t, self.icons, icon_url, face_box, name, FACE_ZOOM)

        tx = face_box.right() + 4.0
        tw = max(12.0, box.right() - tx - 3.0)
        p.setFont(t.font("small", 11))
        p.setPen(t.color("ink" if side == "a" else "ink-2"))
        sname = QFontMetrics(p.font()).elidedText(short_name(name), Qt.ElideRight, int(tw))
        p.drawText(QRectF(tx, by + 7.0, tw, 14.0), Qt.AlignLeft | Qt.AlignVCenter, sname)

        p.setFont(t.font("micro", 10))
        p.setPen(t.color("accent" if highlight else "fig-cap-ink"))
        side_mark = f"{'己' if side == 'a' else '敌'}·" if self.in_replay_view else ""
        meta_txt = f"{side_mark}{star}星" + (f" {status_tag}" if status_tag else "")
        p.drawText(QRectF(tx, by + 20.0, tw, 12.0), Qt.AlignLeft | Qt.AlignVCenter, meta_txt)
        if item_count > 0:
            paint_pips(p, box.right() - 4.0 - item_count * 4.0, box.bottom() - 6.0, min(3, item_count), t.color("ink"))

        # 己方底部实墨楣线，敌方顶部淡墨楣线；施法或选中时描强调色直角框
        if side == "a":
            fill(p, box.x(), box.bottom() - 2, box.width(), 2, t.color("accent" if highlight else "ink"))
        else:
            fill(p, box.x(), box.y(), box.width(), 2, t.color("accent" if highlight else "ink-3"))
        border_col = "accent" if (highlight or uncertain) else ("ink" if side == "a" else "ink-3")
        frame(p, box, t.color(border_col))


class ReplayScrubber(QWidget):
    """自绘直角战斗时间轴刻度条：标出每次施法（短刻）、阵亡（方点）与 30 秒加时线，支持点击与拖拽跳帧。"""

    scrubbed = Signal(int)  # frame_index
    H = 24

    def __init__(self, theme: Theme) -> None:
        super().__init__()
        self.theme = theme
        self.replay: BattleReplay | None = None
        self.frame_index: int = 0
        self.setFixedHeight(self.H)
        self.setMinimumWidth(240)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)

    def set_state(self, replay: BattleReplay | None, frame_index: int) -> None:
        self.replay = replay
        self.frame_index = frame_index
        self.update()

    def _index_at(self, x: float) -> int:
        if not self.replay or len(self.replay.frames) <= 1:
            return 0
        ratio = max(0.0, min(1.0, (x - 4.0) / max(1.0, float(self.width() - 8))))
        return round(ratio * (len(self.replay.frames) - 1))

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self.replay:
            self.scrubbed.emit(self._index_at(event.position().x()))

    def mouseMoveEvent(self, event) -> None:
        if (event.buttons() & Qt.LeftButton) and self.replay:
            self.scrubbed.emit(self._index_at(event.position().x()))

    def paintEvent(self, event) -> None:
        t = self.theme
        p = QPainter(self)
        w = max(20.0, float(self.width() - 8))
        track = QRectF(4.0, 10.0, w, 6.0)
        frame(p, track, t.color("ink-3"))

        rep = self.replay
        if rep and len(rep.frames) > 1:
            total_t = max(1, rep.total_ticks)
            cur_fr = rep.frames[min(self.frame_index, len(rep.frames) - 1)]
            prog = max(0.0, min(1.0, cur_fr.tick / total_t))
            fill(p, track.x() + 1, track.y() + 1, max(2.0, (w - 2.0) * prog), 4.0, t.color("ink"))

            # 30 秒加时分界刻线
            if rep.overtime_tick < total_t:
                ox = track.x() + w * (rep.overtime_tick / total_t)
                fill(p, round(ox), 4.0, 1, 16.0, t.color("accent"))

            # 关键事件刻度（施法=上方细短刻，击杀=上方小方点）
            for ev in rep.key_events:
                ex = track.x() + w * min(1.0, ev.tick / total_t)
                if ev.kind == "kill":
                    block(p, round(ex) - 2, 3.0, 4.0, 4.0, t.color("accent"))
                elif ev.kind == "cast":
                    fill(p, round(ex), 5.0, 1, 4.0, t.color("ink-3"))

            # 当前游标竖针
            kx = track.x() + w * prog
            block(p, round(kx) - 2, 7.0, 4.0, 12.0, t.color("accent"))
        p.end()
