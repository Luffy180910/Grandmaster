"""主题对象：当前的配色、字体，以及怎么应用到整个程序。

字体分工：
- HexAram Kai（霞鹜文楷的子集，OFL）：昵称、签名、英雄名和每页那句「结论」；
- 微软雅黑 UI：正文和表格；
- Bahnschrift（Windows 自带）：胜率、变化、档位字母等数字。
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette

from hexaram.ui.theme.assets import ASSETS
from hexaram.ui.theme.palette import (
    ACCENTS,
    COST_COLORS,
    DARK,
    DEFAULT_ACCENT,
    LIGHT,
    MODES,
    RARITY_COLORS,
    TIER_COLORS,
    TIER_COLORS_LIGHT,
    Palette,
    accent_for,
)
from hexaram.ui.theme.stylesheet import stylesheet


@dataclass
class Fonts:
    kai: str = "KaiTi"
    ui: str = "Microsoft YaHei UI"
    num: str = "Bahnschrift"


def _first_available(candidates: list[str], fallback: str) -> str:
    families = set(QFontDatabase.families())
    for name in candidates:
        if name in families:
            return name
    return fallback


@dataclass
class Theme:
    palette: Palette = field(default_factory=Palette)
    fonts: Fonts = field(default_factory=Fonts)
    mode: str = "dark"
    accent_setting: str = DEFAULT_ACCENT  # 设置里的强调色（深色模式的色值）

    # ------------------------------------------------------------------ 字体
    @classmethod
    def create(cls, accent: str | None = None, mode: str = "dark") -> "Theme":
        theme = cls()
        theme.set_look(accent if accent and QColor(accent).isValid() else DEFAULT_ACCENT, mode)
        kai = "KaiTi"
        font_file = ASSETS / "HexAramKai-Medium.ttf"
        if font_file.exists():
            fid = QFontDatabase.addApplicationFont(str(font_file))
            fams = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
            if fams:
                kai = fams[0]
        theme.fonts = Fonts(
            kai=kai,
            ui=_first_available(["Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC"], "Sans Serif"),
            num=_first_available(["Bahnschrift", "Segoe UI Variable Display", "Segoe UI", "DejaVu Sans"], "Sans Serif"),
        )
        return theme

    def set_look(self, accent: str, mode: str) -> None:
        """换强调色或深浅模式。直接改本对象，已经拿着这个主题的控件重绘后就会用新颜色。"""
        self.mode = mode if mode in MODES else "dark"
        self.accent_setting = accent
        self.palette = replace(LIGHT if self.mode == "light" else Palette(), accent=accent_for(accent, self.mode))

    def accent_for(self, accent: str) -> str:
        """设置里的强调色在当前深浅模式下实际用的色值。"""
        return accent_for(accent, self.mode)

    def hud(self) -> "Theme":
        """叠在客户端和游戏画面上的提示用的主题：始终是深色。"""
        t = Theme(fonts=self.fonts)
        t.set_look(self.accent_setting, "dark")
        return t

    def font(self, role: str, px: int, weight: QFont.Weight = QFont.Normal) -> QFont:
        family = {"kai": self.fonts.kai, "ui": self.fonts.ui, "num": self.fonts.num}[role]
        f = QFont(family)
        f.setPixelSize(px)
        f.setWeight(weight)
        if role != "kai":
            f.setFamilies([family, self.fonts.ui])
        f.setHintingPreference(QFont.PreferNoHinting)
        return f

    def color(self, name: str) -> QColor:
        if name == "brass" and self.accent_setting.lower() == ACCENTS["黄铜"].lower():
            return QColor(accent_for(ACCENTS["三蓝"], self.mode))  # 强调色选了黄铜时，「推荐」改用蓝色，两者才分得开
        return QColor(getattr(self.palette, name))

    def on_image(self, name: str) -> QColor:
        """压在图片上的字和底色：图片有深有浅，两种外观都用深色那一套。"""
        return QColor(getattr(DARK, name))

    def tier_color(self, tier: str) -> QColor:
        table = TIER_COLORS_LIGHT if self.mode == "light" else TIER_COLORS
        return QColor(table.get(tier, table["D"]))

    def rarity_color(self, rarity: str) -> QColor:
        pair = RARITY_COLORS.get(rarity, RARITY_COLORS["silver"])
        return QColor(pair[1] if self.mode == "light" else pair[0])

    def cost_color(self, cost: int) -> QColor:
        pair = COST_COLORS.get(cost, COST_COLORS[1])
        return QColor(pair[1] if self.mode == "light" else pair[0])

    def soft(self, name: str, alpha: int) -> QColor:
        c = self.color(name)
        c.setAlpha(alpha)
        return c

    def delta_color(self, delta_pp: float | None) -> QColor:
        if delta_pp is None or abs(delta_pp) < 0.05:
            return self.color("fog")
        return self.color("up") if delta_pp > 0 else self.color("down")

    def on_accent(self) -> str:
        """写在强调色按钮上的文字颜色。"""
        return "#FFFFFF" if self.mode == "light" else "#0D151D"

    # ------------------------------------------------------------------ 应用到程序
    def qpalette(self) -> QPalette:
        p = self.palette
        pal = QPalette()
        for role, value in (
            (QPalette.Window, p.ink), (QPalette.WindowText, p.chalk), (QPalette.Base, p.panel),
            (QPalette.AlternateBase, p.deck), (QPalette.Text, p.chalk), (QPalette.Button, p.panel),
            (QPalette.ButtonText, p.chalk), (QPalette.ToolTipBase, p.panel), (QPalette.ToolTipText, p.chalk),
            (QPalette.Highlight, p.accent), (QPalette.HighlightedText, self.on_accent()), (QPalette.PlaceholderText, p.dim),
            (QPalette.Link, p.accent), (QPalette.Mid, p.line), (QPalette.Dark, p.deck), (QPalette.Light, p.line),
        ):
            pal.setColor(role, QColor(value))
        pal.setColor(QPalette.Disabled, QPalette.Text, QColor(p.dim))
        pal.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(p.dim))
        return pal

    def apply(self, app) -> None:
        """设置 Fusion 风格、深色调色板、默认字体和样式表。"""
        app.setStyle("Fusion")
        app.setPalette(self.qpalette())
        app.setFont(self.font("ui", 13))
        app.setStyleSheet(stylesheet(self))
