"""叠在客户端和游戏画面上的悬浮面板，不用切到助手窗口也能看到建议。

- 选人面板：选人阶段贴在客户端窗口一侧（大乱斗没有敌方队伍那一栏，右侧默认是空的），
  显示当前英雄、替补席和队友的胜率对比。
- 出装面板：局内贴在游戏画面左侧，默认阵亡时（可以买装备的时候）显示，也可以用热键常驻。
- 选海克斯的提示由 :mod:`hexaram.ui.ingame.overlay` 画在每张卡底部。
- 自动接受的倒数小窗在 :mod:`hexaram.ui.ingame.accept`，打开了自动接受才会出现。

前三种只在目标窗口处于最前面时显示，切到别的程序会自动隐藏；倒数小窗一直显示，随时能取消。
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QObject, QPointF, QRect, QRectF, QTimer, Signal
from PySide6.QtGui import QPainter, QPainterPath
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout

from hexaram.engine import ChampSelectAdvice
from hexaram.engine.items import BuildAdvice
from hexaram.geometry import Rect
from hexaram.services.auto_accept import AcceptState
from hexaram.services.models import IN_GAME_PHASES
from hexaram.system.windows import CLIENT_WINDOW_CLASS, GAME_WINDOW_CLASS, WindowInfo, window_info
from hexaram.ui.icons import IconCache
from hexaram.ui.ingame.accept import AcceptPrompt
from hexaram.ui.ingame.passthrough import PassthroughWindow
from hexaram.ui.theme import Theme, hex_path
from hexaram.ui.widgets.aram.builds import BuildStrip
from hexaram.ui.widgets.aram.champions import ChampionBars
from hexaram.ui.wording import reroll_text


# ====================================================================== 纯逻辑（便于测试）
def anchor_rect(target: Rect, size: tuple[int, int], side: str, top_frac: float, margin: int, dpr: float) -> QRect:
    """面板在屏幕上的位置（逻辑像素）。target 为物理像素；size 为面板逻辑尺寸。"""
    w, h = size
    tl, tt = target.left / dpr, target.top / dpr
    tw, th = target.width / dpr, target.height / dpr
    x = tl + tw - w - margin if side == "right" else tl + margin
    y = tt + th * top_frac
    y = min(y, tt + th - h - margin)  # 不超出窗口底部
    return QRect(int(x), int(max(tt, y)), int(w), int(h))


@dataclass(frozen=True)
class HudState:
    phase: str | None
    has_champ_advice: bool
    has_build_advice: bool
    client: WindowInfo | None
    game: WindowInfo | None
    is_dead: bool
    pinned: bool


def champ_hud_visible(enabled: bool, s: HudState) -> bool:
    return bool(enabled and s.phase == "ChampSelect" and s.has_champ_advice and s.client and s.client.foreground)


def build_hud_visible(mode: str, s: HudState) -> bool:
    if mode == "off" or not s.has_build_advice or not s.game or not s.game.foreground:
        return False
    in_game = s.phase in IN_GAME_PHASES or s.phase is None
    if not in_game:
        return False
    return mode == "always" or s.pinned or s.is_dead


# ====================================================================== 面板基类
class HudPanel(PassthroughWindow):
    WIDTH = 320

    def __init__(self, theme: Theme) -> None:
        super().__init__()
        self.theme = theme  # 由 HudManager 传入，始终是深色
        self.setFixedWidth(self.WIDTH)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(16, 12, 16, 12)
        self.lay.setSpacing(6)

        head = QHBoxLayout()
        head.setSpacing(8)
        self.title = QLabel()
        self.title.setFont(theme.font("kai", 16))
        head.addSpacing(16)  # 留给左上角的小六边形
        head.addWidget(self.title, 1)
        self.lay.addLayout(head)

    def _label(self, px: int = 12, color: str = "fog", kai: bool = False, wrap: bool = True) -> QLabel:
        lb = QLabel()
        lb.setFont(self.theme.font("kai" if kai else "ui", px))
        lb.setWordWrap(wrap)
        lb.setStyleSheet(f"color: {getattr(self.theme.palette, color)};")
        return lb

    def place(self, target: Rect, side: str, top_frac: float) -> None:
        self.adjustSize()
        self.setGeometry(anchor_rect(target, (self.WIDTH, self.sizeHint().height()), side, top_frac, 16, self.dpr()))

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, 12, 12)
        p.fillPath(path, t.soft("deck", 240))
        p.fillPath(hex_path(QPointF(22, 12 + self.title.height() / 2), 5), t.color("accent"))
        p.end()


# ====================================================================== 选人面板
class ChampSelectHud(HudPanel):
    WIDTH = 350

    def __init__(self, theme: Theme, icons: IconCache | None = None) -> None:
        super().__init__(theme)
        self.title.setText("选人建议")
        self.verdict = self._label(15, "brass", kai=True)
        self.bars = ChampionBars(theme, icons, compact=True)
        self.note = self._label(11, "fog")
        self.lay.addWidget(self.verdict)
        self.lay.addWidget(self.bars)
        self.lay.addWidget(self.note)

    def set_advice(self, advice: ChampSelectAdvice | None) -> bool:
        if advice is None or advice.current is None:
            return False
        self.verdict.setText(advice.summary)
        self.verdict.setStyleSheet(f"color: {self.theme.palette.brass if advice.best_swap else self.theme.palette.chalk};")
        rows = [advice.current] + list(advice.bench) + list(advice.teammates)
        self.bars.set_options(rows)
        if advice.reroll_gain_pp is not None:
            self.note.setText(reroll_text(advice))
            self.note.show()
        else:
            self.note.hide()
        self.adjustSize()
        return True


# ====================================================================== 出装面板
class BuildHud(HudPanel):
    """游戏里的出装面板：一排推荐六件，下面一行后续可换的装备和对面阵容。"""

    WIDTH = 330

    def __init__(self, theme: Theme, icons: IconCache | None, hotkey: str) -> None:
        super().__init__(theme)
        self.icons = icons
        self.strip = BuildStrip(theme, icons, size=36, names=False)
        self.lay.addWidget(self.strip)
        self.names = self._label(11, "fog")
        self.lay.addWidget(self.names)
        self.extra = self._label(12, "chalk")
        self.lay.addWidget(self.extra)
        self.footer = self._label(10, "dim", wrap=False)
        self.footer.setText(f"按 {hotkey.upper()} 显示或隐藏")
        self.lay.addWidget(self.footer)

    def set_advice(self, advice: BuildAdvice | None, champion_name: str) -> bool:
        if advice is None or not advice.routes:
            return False
        self.title.setText(f"{champion_name}出装")
        core = len(advice.routes[advice.route_index].items)
        self.strip.set_items(advice.full_build, core=core)
        self.names.setText(" → ".join(i.name for i in advice.full_build))
        lines = []
        if advice.enemy is not None:
            lines.append(advice.enemy.label)
        later = [o.name for o in advice.next_items if o.item_id not in {i.item_id for i in advice.full_build}][:3]
        if later:
            lines.append("也可以换：" + "、".join(later))
        if advice.destiny:
            d = advice.destiny[0]
            wr = "" if d.win_rate is None else f" {d.win_rate:.1%}"
            lines.append(f"命运之武器首件：{d.name}{wr}")
        lines += [h for h in advice.hints if not h.startswith("已拿「命运之武器」")]
        self.extra.setText("\n".join(lines))
        self.extra.setVisible(bool(lines))
        self.adjustSize()
        return True


# ====================================================================== 调度
class HudManager(QObject):
    """根据游戏阶段、窗口位置和设置，决定两个面板和倒数小窗显示在哪、是否显示。"""

    toggleRequested = Signal()  # 热键线程发出，切换出装面板常驻

    def __init__(self, controller, theme: Theme, icons: IconCache | None, window_finder=window_info) -> None:
        super().__init__()
        self.c = controller
        self.s = controller.settings
        self.theme = theme = theme.hud()  # 叠在客户端和游戏上，不跟着浅色模式变
        self.window_finder = window_finder
        self.champ = ChampSelectHud(theme, icons)
        self.build = BuildHud(theme, icons, self.s.hud_build_hotkey)
        self.accept = AcceptPrompt(theme)
        self._has_champ = False
        self._has_build = False
        self.pinned = False
        controller.champSelectChanged.connect(self._on_champ)
        controller.buildChanged.connect(self._on_build)
        controller.clientChanged.connect(lambda _snap: self.refresh())  # 阶段、阵亡状态变化时立即刷新
        controller.auto_accept.changed.connect(self._on_accept)
        self.accept.cancelled.connect(controller.auto_accept.cancel)
        self.toggleRequested.connect(self.toggle_build)
        self.timer = QTimer(self)
        self.timer.setInterval(400)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()

    def _on_champ(self, advice) -> None:
        self._has_champ = self.champ.set_advice(advice)
        self.refresh()

    def _on_build(self, advice) -> None:
        name = self.c.dataset.champion_name(advice.champion_id) if (advice and self.c.dataset) else ""
        self._has_build = self.build.set_advice(advice, name)
        self.refresh()

    def _on_accept(self, state: AcceptState | None) -> None:
        if state is None:
            self.accept.hide()
            return
        client = self.window_finder(CLIENT_WINDOW_CLASS)
        self.accept.show_state(state, client.rect if client else None)

    def toggle_build(self) -> None:
        self.pinned = not self.pinned
        self.refresh()

    def state(self) -> HudState:
        snap = self.c.snapshot
        live = snap.live
        return HudState(
            phase=snap.phase,
            has_champ_advice=self._has_champ,
            has_build_advice=self._has_build,
            client=self.window_finder(CLIENT_WINDOW_CLASS),
            game=self.window_finder(GAME_WINDOW_CLASS),
            is_dead=bool(live and live.is_dead),
            pinned=self.pinned,
        )

    def refresh(self) -> None:
        st = self.state()
        if champ_hud_visible(self.s.hud_champ_select, st):
            self.champ.place(st.client.rect, self.s.hud_champ_side, 0.16)
            self.champ.show()
            self.champ.update()
        else:
            self.champ.hide()
        if build_hud_visible(self.s.hud_build, st):
            self.build.place(st.game.rect, "left", 0.26)
            self.build.show()
            self.build.update()
        else:
            self.build.hide()

    def set_accent(self, accent: str) -> None:
        self.theme.set_look(accent, "dark")
        for w in (self.champ, self.build):
            w.update()
        self.accept.restyle()

    def close(self) -> None:
        self.timer.stop()
        for w in (self.champ, self.build, self.accept):
            w.close()
