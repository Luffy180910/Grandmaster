"""叠在客户端和游戏画面上的悬浮面板，不用切到助手窗口也能看到建议。

- 选人面板：选人阶段贴在客户端窗口一侧（大乱斗没有敌方队伍那一栏，右侧默认是空的），
  显示当前英雄、替补席和队友的胜率对比。
- 出装面板：局内贴在游戏画面左侧，默认阵亡时（可以买装备的时候）显示，也可以用热键常驻。
- 海克斯三选一的提示仍由 :mod:`hexaram.ui.overlay` 画在卡片下方。

所有面板都是置顶、点击穿透、不抢焦点、不会被截屏识别进去的窗口；只在目标窗口处于最前面时显示，
切到别的程序会自动隐藏。
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

from PySide6.QtCore import QObject, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from hexaram.engine import ChampSelectAdvice
from hexaram.engine.items import BuildAdvice
from hexaram.ui.icons import IconCache
from hexaram.ui.theme import Theme, hex_path
from hexaram.ui.widgets import ChampionBars
from hexaram.vision.capture import CLIENT_WINDOW_CLASS, GAME_WINDOW_CLASS, Rect, WindowInfo, window_info

IN_GAME_PHASES = {"GameStart", "InProgress", "Reconnect"}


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
class HudPanel(QWidget):
    WIDTH = 320

    def __init__(self, theme: Theme) -> None:
        super().__init__(None)
        self.theme = theme
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
            | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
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

    def dpr(self) -> float:
        screen = self.screen() or QGuiApplication.primaryScreen()
        return screen.devicePixelRatio() if screen else 1.0

    def place(self, target: Rect, side: str, top_frac: float) -> None:
        self.adjustSize()
        self.setGeometry(anchor_rect(target, (self.WIDTH, self.sizeHint().height()), side, top_frac, 16, self.dpr()))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if sys.platform == "win32":  # 不被截屏识别进去
            try:
                import ctypes
                from ctypes import wintypes

                fn = ctypes.windll.user32.SetWindowDisplayAffinity
                fn.argtypes = [wintypes.HWND, wintypes.DWORD]
                fn(int(self.winId()), 0x11)
            except Exception:
                pass

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, 10, 10)
        p.fillPath(path, QColor(19, 28, 39, 232))
        p.setPen(QPen(t.color("line"), 1.2))
        p.drawPath(path)
        p.fillPath(hex_path(QPointF(22, 12 + self.title.height() / 2), 6), t.color("accent"))
        p.end()


# ====================================================================== 选人面板
class ChampSelectHud(HudPanel):
    WIDTH = 350

    def __init__(self, theme: Theme) -> None:
        super().__init__(theme)
        self.title.setText("选人建议")
        self.verdict = self._label(15, "brass", kai=True)
        self.bars = ChampionBars(theme, compact=True)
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
            self.note.setText(f"掷骰子期望 {advice.reroll_gain_pp:+.1f}%（旧英雄能换回）；{advice.reroll_mean_pp:+.1f}%（换不回）")
            self.note.show()
        else:
            self.note.hide()
        self.adjustSize()
        return True


# ====================================================================== 出装面板
class RouteStrip(QWidget):
    ICON = 34

    def __init__(self, theme: Theme, icons: IconCache | None) -> None:
        super().__init__()
        self.theme = theme
        self.icons = icons
        self.route = None
        self.best = False
        self.setFixedHeight(self.ICON + 22)
        if icons is not None:
            icons.loaded.connect(lambda _url: self.update())

    def set_route(self, route, best: bool) -> None:
        self.route, self.best = route, best
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        if self.route is None:
            return
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        x = 0.0
        size = self.ICON
        for i, it in enumerate(self.route.items):
            if i:
                p.setPen(QPen(t.color("dim"), 1.4))
                cy = size / 2
                p.drawPolyline([QPointF(x + 4, cy - 5), QPointF(x + 9, cy), QPointF(x + 4, cy + 5)])
                x += 14
            box = QRectF(x, 0, size, size)
            clip = QPainterPath()
            clip.addRoundedRect(box, 5, 5)
            pm = self.icons.get(it.icon) if self.icons else None
            if pm is not None:
                p.setClipPath(clip)
                p.drawPixmap(box.toRect(), pm)
                p.setClipping(False)
            else:
                p.fillPath(clip, t.color("panel"))
                p.setFont(t.font("kai", 15))
                p.setPen(t.color("fog"))
                p.drawText(box, Qt.AlignCenter, it.name[:1])
            p.setPen(QPen(t.color("up") if it.owned else t.color("line"), 2 if it.owned else 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(box, 5, 5)
            x += size
        # 胜率
        wr = "-" if self.route.win_rate is None else f"{self.route.win_rate:.1%}"
        p.setFont(t.font("num", 17, QFont.DemiBold))
        p.setPen(t.color("brass") if self.best else t.color("chalk"))
        p.drawText(QRectF(x + 8, 0, self.width() - x - 8, size), Qt.AlignVCenter | Qt.AlignRight, wr)
        # 名字
        names = " → ".join(it.name for it in self.route.items)
        p.setFont(t.font("ui", 11))
        p.setPen(t.color("fog"))
        p.drawText(QRectF(0, size + 3, self.width(), 18), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(p.font()).elidedText(names, Qt.ElideRight, self.width()))
        p.end()


class BuildHud(HudPanel):
    WIDTH = 310

    def __init__(self, theme: Theme, icons: IconCache | None, hotkey: str) -> None:
        super().__init__(theme)
        self.icons = icons
        self.strips = [RouteStrip(theme, icons) for _ in range(2)]
        for s in self.strips:
            self.lay.addWidget(s)
        self.extra = self._label(12, "chalk")
        self.footer = self._label(10, "dim", wrap=False)
        self.footer.setText(f"{hotkey.upper()} 显示/隐藏")
        self.lay.addWidget(self.extra)
        self.lay.addWidget(self.footer)

    def set_advice(self, advice: BuildAdvice | None, champion_name: str) -> bool:
        if advice is None or not advice.routes:
            return False
        self.title.setText(f"{champion_name}出装")
        for i, strip in enumerate(self.strips):
            if i < len(advice.routes):
                strip.set_route(advice.routes[i], best=i == 0)
                strip.show()
            else:
                strip.hide()
        lines = []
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
    """根据游戏阶段、窗口位置和设置，决定两个面板显示在哪、是否显示。"""

    toggleRequested = Signal()  # 热键线程发出，切换出装面板常驻

    def __init__(self, controller, theme: Theme, icons: IconCache | None, window_finder=window_info) -> None:
        super().__init__()
        self.c = controller
        self.s = controller.settings
        self.theme = theme
        self.window_finder = window_finder
        self.champ = ChampSelectHud(theme)
        self.build = BuildHud(theme, icons, self.s.hud_build_hotkey)
        self._has_champ = False
        self._has_build = False
        self.pinned = False
        controller.champSelectChanged.connect(self._on_champ)
        controller.buildChanged.connect(self._on_build)
        controller.clientChanged.connect(lambda _snap: self.refresh())  # 阶段、阵亡状态变化时立即刷新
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

    def apply_theme(self, theme: Theme) -> None:
        self.theme = theme
        for w in (self.champ, self.build):
            w.theme = theme
            w.update()

    def close(self) -> None:
        self.timer.stop()
        self.champ.close()
        self.build.close()
