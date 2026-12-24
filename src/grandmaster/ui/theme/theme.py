"""主题对象：当前的颜色、字体，以及怎么应用到整个程序。"""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QPalette

from grandmaster.ui.theme import fonts as typefaces
from grandmaster.ui.theme.fonts import Fonts
from grandmaster.ui.theme.palette import DEFAULT_ACCENT, MODES, brand_for, parse, tokens
from grandmaster.ui.theme.stylesheet import stylesheet


class Theme:
    def __init__(self, fonts: Fonts | None = None) -> None:
        self.fonts = fonts or Fonts()
        self.set_look(DEFAULT_ACCENT, "light")

    @classmethod
    def create(cls, accent: str | None = None, mode: str = "light") -> "Theme":
        theme = cls(typefaces.load())
        theme.set_look(accent if accent and QColor(accent).isValid() else DEFAULT_ACCENT, mode)
        return theme

    def set_look(self, accent: str, mode: str) -> None:
        """换强调色或深浅模式。直接改本对象，已经拿着这个主题的控件重绘后就会用新颜色。"""
        self.mode = mode if mode in MODES else "light"
        self.accent_setting = accent  # 设置里的强调色（深色外观的色值）
        self.tokens = tokens(self.mode, accent)

    def hud(self) -> "Theme":
        """叠在客户端和游戏画面上的提示用的主题：始终是深色。"""
        t = Theme(self.fonts)
        t.set_look(self.accent_setting, "dark")
        return t

    # ------------------------------------------------------------------ 颜色
    def color(self, name: str, alpha: int | None = None) -> QColor:
        """设计系统里的颜色名，例如 ``ink-2``。没有这个名字会直接报错，免得画出一片黑。"""
        c = parse(self.tokens[name])
        if alpha is not None:
            c.setAlpha(alpha)
        return c

    def css(self, name: str) -> str:
        """写进样式表的颜色。"""
        c = self.color(name)
        return c.name() if c.alpha() == 255 else f"rgba({c.red()},{c.green()},{c.blue()},{c.alpha()})"

    def swatch(self, accent: str) -> QColor:
        """设置里的一种强调色，在当前外观下是什么样。"""
        brand = brand_for(accent)
        return QColor(brand.dark if self.mode == "dark" else brand.light)

    def delta_color(self, delta: float | None) -> QColor:
        """胜率变高、变低；差不多一样的用正文的颜色。"""
        if delta is None or abs(delta) < 0.05:
            return self.color("ink-2")
        return self.color("diff-add" if delta > 0 else "diff-del")

    # ------------------------------------------------------------------ 字体
    def font(self, style: str, px: int | None = None, weight: int | None = None) -> QFont:
        """设计系统里的字体样式名，例如 ``cell``、``data``，见 :data:`grandmaster.ui.theme.fonts.STYLES`。"""
        return typefaces.make(self.fonts, style, px, weight)

    def font_css(self, style: str) -> str:
        """同一种样式，写进控件自己的样式表时用。"""
        return typefaces.css(self.fonts, style)

    # ------------------------------------------------------------------ 应用到程序
    def qpalette(self) -> QPalette:
        pal = QPalette()
        for role, name in (
            (QPalette.Window, "bg"), (QPalette.WindowText, "ink"), (QPalette.Base, "bg"), (QPalette.AlternateBase, "bg-raised"),
            (QPalette.Text, "ink"), (QPalette.Button, "bg"), (QPalette.ButtonText, "ink"), (QPalette.ToolTipBase, "panel-2"),
            (QPalette.ToolTipText, "ink"), (QPalette.Highlight, "tile"), (QPalette.HighlightedText, "tile-ink"),
            (QPalette.PlaceholderText, "fig-cap-ink"), (QPalette.Link, "ink"), (QPalette.Mid, "ink-4"), (QPalette.Dark, "ink-3"),
            (QPalette.Light, "bg-raised"), (QPalette.Midlight, "line-soft"),
        ):
            pal.setColor(role, self.color(name))
        for role in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
            pal.setColor(QPalette.Disabled, role, self.color("ink-4"))
        return pal

    def apply(self, app) -> None:
        """设置 Fusion 风格、调色板、默认字体和样式表。

        换样子时先清空再设：直接换成另一份的话，Qt 会从每个控件往下各刷一遍，套了几层就重复几遍，要慢三倍。
        """
        if app.styleSheet():
            app.setStyleSheet("")
        else:
            app.setStyle("Fusion")
        app.setPalette(self.qpalette())
        app.setFont(self.font("cell"))
        app.setStyleSheet(stylesheet(self))
