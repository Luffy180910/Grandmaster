"""视觉主题：配色、字体、样式表和几个共用的绘制函数。

设计思路：「海克斯就是六边形」。英雄、海克斯、头像、档位全部放在六边形里，首页是英雄头像拼成的蜂窝；
其余部分保持安静：没有多余的框线，靠留白和字号分层次。

两套配色：「深色」适合和游戏一起开着，「浅色」取自嚎哭深渊的冰面。游戏画面上的提示始终用深色
（见 :meth:`Theme.hud`），因为它们叠在游戏画面上。

颜色分工：麦秆黄只表示「推荐」，绿 / 红只表示胜率变高 / 变低，强调色（设置里可换）只用在当前位置和按钮上。

字体分工：
- HexAram Kai（霞鹜文楷的子集，OFL）：昵称、签名、英雄名和每页那句「结论」；
- 微软雅黑 UI：正文和表格；
- Bahnschrift（Windows 自带）：胜率、变化、档位字母等数字。
"""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontDatabase,
    QIcon,
    QImage,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
    QTransform,
)

ASSETS = Path(__file__).resolve().parent / "assets"
# 程序不再自带头像图片（仓库公开后不分发第三方版权图片）；放一张 avatar.jpg 到 assets 也会被当作默认头像
DEFAULT_AVATAR = ASSETS / "avatar.jpg"


def resolve_avatar(setting: str) -> str:
    """设置里的头像值 → 实际图片路径（空字符串表示画字母徽记）。

    ""：默认（有 assets/avatar.jpg 就用它，否则字母徽记）；"monogram"：字母徽记；其他：用户选的本地图片。
    """
    if setting == "monogram":
        return ""
    if setting and setting != "monogram" and Path(setting).exists():
        return setting
    return str(DEFAULT_AVATAR) if DEFAULT_AVATAR.exists() else ""

# 名称 → (深色模式, 浅色模式)。设置里保存的是深色模式的色值，浅色模式换成更深的同色系，保证看得清
ACCENT_PAIRS: dict[str, tuple[str, str]] = {
    "三蓝": ("#58C4DD", "#10708B"),
    "黄铜": ("#D4A35E", "#88601A"),
    "青绿": ("#5CD0B3", "#127460"),
    "珊瑚": ("#E57A6E", "#B34133"),
    "紫晶": ("#A48BE0", "#6A4DBE"),
}
ACCENTS: dict[str, str] = {name: pair[0] for name, pair in ACCENT_PAIRS.items()}
DEFAULT_ACCENT = ACCENTS["三蓝"]
MODES = {"light": "浅色", "dark": "深色"}

TIER_COLORS: dict[str, str] = {
    "S": "#F2C35E",
    "A": "#E8A06A",
    "B": "#93C7A4",
    "C": "#93A6B8",
    "D": "#6F8190",
}
TIER_COLORS_LIGHT: dict[str, str] = {
    "S": "#8B5F07",
    "A": "#A35226",
    "B": "#3A744D",
    "C": "#566A7C",
    "D": "#63707B",
}
# 稀有度：棱彩 / 黄金 / 白银（和游戏里的卡框一致）
RARITY_COLORS = {"prismatic": ("#B79BF0", "#7C5BC9"), "gold": ("#E2B45A", "#A06E08"), "silver": ("#AEBECB", "#6B7D8C")}


@dataclass
class Palette:
    ink: str = "#111A23"  # 页面底色
    deck: str = "#0D151D"  # 侧栏
    panel: str = "#1A2632"  # 卡片、输入框
    line: str = "#2F404F"  # 输入框、按钮的描边
    hair: str = "#1D2935"  # 分隔线（比描边更淡）
    chalk: str = "#EDF3F7"  # 主要文字
    fog: str = "#9DAEBC"  # 次要文字
    dim: str = "#7E90A2"  # 更弱的文字
    brass: str = "#E3B45C"  # 推荐
    up: str = "#5FD1AE"  # 胜率变高
    down: str = "#F0857A"  # 胜率变低
    accent: str = DEFAULT_ACCENT


LIGHT = Palette(
    ink="#F1F5F8", deck="#E4ECF1", panel="#FFFFFF", line="#C3D0D9", hair="#DBE4EA",
    chalk="#15212C", fog="#4C5D6B", dim="#5B6977", brass="#895E07", up="#107557", down="#B63E2D",
    accent=ACCENT_PAIRS["三蓝"][1],
)


# 程序图标专用的底色，不要跟着界面配色一起改：图标会写进「海斗助手_ExecutionStub.exe」，这个文件一变，
# Velopack 生成增量包时会因为中文文件名失败，大家就只能下载完整包
ICON_PALETTE = Palette(ink="#131C27", deck="#182433", brass="#D4A35E")


def _accent_for(accent: str, mode: str) -> str:
    if mode != "light":
        return accent
    for dark, light in ACCENT_PAIRS.values():
        if dark.lower() == accent.lower():
            return light
    return QColor(accent).darker(150).name()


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
        self.palette = replace(LIGHT if self.mode == "light" else Palette(), accent=_accent_for(accent, self.mode))

    def accent_for(self, accent: str) -> str:
        """设置里的强调色在当前深浅模式下实际用的色值。"""
        return _accent_for(accent, self.mode)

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
            return QColor(_accent_for(ACCENTS["三蓝"], self.mode))  # 强调色选了黄铜时，「推荐」改用蓝色，两者才分得开
        return QColor(getattr(self.palette, name))

    def tier_color(self, tier: str) -> QColor:
        table = TIER_COLORS_LIGHT if self.mode == "light" else TIER_COLORS
        return QColor(table.get(tier, table["D"]))

    def rarity_color(self, rarity: str) -> QColor:
        pair = RARITY_COLORS.get(rarity, RARITY_COLORS["silver"])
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
        app.setStyleSheet(self.stylesheet())
        app.setWindowIcon(app_icon(self))

    # ------------------------------------------------------------------ 样式表
    def stylesheet(self) -> str:
        p = self.palette
        chevron = (ASSETS / ("chevron-light.svg" if self.mode == "light" else "chevron.svg")).as_posix()
        c = QColor(p.accent)
        soft = f"rgba({c.red()},{c.green()},{c.blue()},{40 if self.mode == 'dark' else 28})"
        hover = QColor(p.accent).lighter(110).name() if self.mode == "dark" else QColor(p.accent).darker(112).name()
        return f"""
QWidget {{ color: {p.chalk}; }}
QMainWindow, #page, #stage {{ background: {p.ink}; }}
#rail {{ background: {p.deck}; }}
QLabel {{ background: transparent; }}
QLabel[role="title"] {{ font-size: 20px; font-weight: 600; }}
QLabel[role="muted"] {{ color: {p.fog}; }}
QLabel[role="faint"] {{ color: {p.dim}; font-size: 12px; }}
QLabel[role="section"] {{ color: {p.chalk}; font-size: 15px; font-weight: 600; }}
QLabel a {{ color: {p.accent}; }}

QFrame#card {{ background: {p.panel}; border: 1px solid {p.panel}; border-radius: 12px; }}
QFrame#card[best="true"] {{ border: 1px solid {self.color("brass").name()}; }}
QFrame#chip {{ background: {p.panel}; border-radius: 8px; }}
QFrame#empty {{ border: none; }}
QFrame#rule {{ background: {p.hair}; max-height: 1px; min-height: 1px; border: none; }}

QPushButton {{
    background: {p.panel}; border: 1px solid {p.line}; border-radius: 8px;
    padding: 7px 14px; color: {p.chalk};
}}
QPushButton:hover {{ border-color: {p.accent}; color: {p.accent}; }}
QPushButton:pressed {{ background: {soft}; }}
QPushButton:focus {{ border-color: {p.accent}; }}
QPushButton:disabled {{ color: {p.dim}; border-color: {p.hair}; }}
QPushButton[kind="primary"] {{ background: {p.accent}; color: {self.on_accent()}; border: 1px solid {p.accent}; font-weight: 600; }}
QPushButton[kind="primary"]:hover {{ background: {hover}; border-color: {hover}; color: {self.on_accent()}; }}
QPushButton[kind="link"] {{ background: transparent; border: none; color: {p.fog}; padding: 3px 0px; text-align: left; }}
QPushButton[kind="link"]:hover, QPushButton[kind="link"]:focus {{ color: {p.accent}; }}
QPushButton[kind="version"] {{ background: transparent; border: none; color: {p.dim}; font-size: 12px; padding: 3px 0px; text-align: left; }}
QPushButton[kind="version"][alert="true"] {{ color: {p.down}; }}
QPushButton[kind="version"]:hover, QPushButton[kind="version"]:focus {{ color: {p.accent}; }}
QPushButton[kind="seg"] {{ background: transparent; border: none; border-radius: 7px; padding: 5px 14px; color: {p.fog}; }}
QPushButton[kind="seg"]:hover {{ color: {p.chalk}; }}
QPushButton[kind="seg"]:focus {{ color: {p.accent}; }}
QPushButton[kind="seg"]:checked {{ background: {soft}; color: {p.accent}; font-weight: 600; }}

QLineEdit, QComboBox, QDoubleSpinBox {{
    background: {p.panel}; border: 1px solid {p.hair}; border-radius: 8px;
    padding: 7px 12px; selection-background-color: {p.accent}; selection-color: {self.on_accent()};
}}
QLineEdit:hover, QComboBox:hover, QDoubleSpinBox:hover {{ border-color: {p.line}; }}
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus {{ border-color: {p.accent}; }}
QComboBox QLineEdit {{ border: none; padding: 0; background: transparent; }}
QComboBox::drop-down {{ border: none; width: 28px; }}
QComboBox::down-arrow {{ image: url("{chevron}"); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{
    background: {p.panel}; border: 1px solid {p.line}; padding: 4px;
    selection-background-color: {soft}; selection-color: {p.chalk}; outline: none;
}}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p.line}; border-radius: 3px; min-height: 36px; }}
QScrollBar::handle:vertical:hover {{ background: {p.dim}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; }}
QScrollBar:horizontal {{ height: 0px; }}
QScrollArea {{ background: transparent; border: none; }}
QToolTip {{ background: {p.panel}; color: {p.chalk}; border: 1px solid {p.line}; padding: 6px; }}
"""


# ====================================================================== 绘制
def hex_points(center: QPointF, radius: float, pointy: bool = True) -> list[QPointF]:
    start = -90 if pointy else 0
    return [
        QPointF(center.x() + radius * math.cos(math.radians(start + 60 * i)),
                center.y() + radius * math.sin(math.radians(start + 60 * i)))
        for i in range(6)
    ]


def hex_path(center: QPointF, radius: float, pointy: bool = True) -> QPainterPath:
    pts = hex_points(center, radius, pointy)
    path = QPainterPath(pts[0])
    for pt in pts[1:]:
        path.lineTo(pt)
    path.closeSubpath()
    return path


def paint_facets(p: QPainter, center: QPointF, radius: float, color: QColor, alpha: int = 60) -> None:
    """六边形内部的晶面线：中心到三个相间顶点，再连一个内六边形。"""
    c = QColor(color)
    c.setAlpha(alpha)
    p.setPen(QPen(c, max(1.0, radius / 28)))
    pts = hex_points(center, radius)
    inner = hex_points(center, radius * 0.48)
    for i in (0, 2, 4):
        p.drawLine(inner[i], pts[i])
    for i in (1, 3, 5):
        p.drawLine(center, inner[i])
    p.drawPath(hex_path(center, radius * 0.48))


def fill_with_pixmap(p: QPainter, path: QPainterPath, pm: QPixmap, zoom: float = 1.0) -> None:
    """用图片填满一个形状。用画刷而不是裁剪，边缘才有抗锯齿。zoom 大于 1 时裁掉图片四周的黑边。"""
    box = path.boundingRect()
    side = max(box.width(), box.height()) * zoom
    k = side / max(1.0, min(pm.width(), pm.height()))
    tr = QTransform()
    tr.translate(box.center().x() - pm.width() * k / 2, box.center().y() - pm.height() * k / 2)
    tr.scale(k, k)
    brush = QBrush(pm)
    brush.setTransform(tr)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.fillPath(path, brush)


def style_titlebar(widget, theme: Theme) -> None:
    """让 Windows 的标题栏和界面同色（Win11 可以指定颜色，Win10 只能切换深浅）。"""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute
        hwnd = ctypes.c_void_p(int(widget.winId()))

        def put(attr: int, value: int) -> None:
            v = ctypes.c_int(value)
            dwm(hwnd, ctypes.c_uint(attr), ctypes.byref(v), ctypes.sizeof(v))

        def colorref(name: str) -> int:
            q = theme.color(name)
            return q.red() | (q.green() << 8) | (q.blue() << 16)

        put(20, 1 if theme.mode == "dark" else 0)  # DWMWA_USE_IMMERSIVE_DARK_MODE
        put(35, colorref("deck"))  # DWMWA_CAPTION_COLOR
        put(36, colorref("fog"))  # DWMWA_TEXT_COLOR
    except Exception:  # noqa: BLE001  旧系统不支持就保持默认标题栏
        pass


def paint_tier_badge(p: QPainter, theme: Theme, center: QPointF, radius: float, tier: str) -> None:
    color = theme.tier_color(tier)
    fill = QColor(color)
    fill.setAlpha(38)
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    path = hex_path(center, radius)
    p.fillPath(path, fill)
    p.setPen(QPen(color, max(1.5, radius / 12)))
    p.drawPath(path)
    p.setFont(theme.font("num", int(radius * 1.05), QFont.DemiBold))
    p.setPen(color)
    p.drawText(QRectF(center.x() - radius, center.y() - radius, radius * 2, radius * 2), Qt.AlignCenter, tier)
    p.restore()


def avatar_pixmap(theme: Theme, size: int, nickname: str, image_path: str = "", dpr: float = 1.0) -> QPixmap:
    """六边形头像：有图片就裁成六边形，否则画一个带晶面的字母徽记。"""
    px = int(size * dpr)
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    c = QPointF(px / 2, px / 2)
    r = px / 2 - max(2.0, px / 40)
    path = hex_path(c, r)
    accent = theme.color("accent")

    image = QImage(image_path) if image_path else QImage()
    if not image.isNull():
        side = min(image.width(), image.height())
        image = image.copy((image.width() - side) // 2, (image.height() - side) // 2, side, side)
        fill_with_pixmap(p, path, QPixmap.fromImage(image))
    else:
        p.fillPath(path, theme.color("panel"))
        paint_facets(p, c, r, accent, 70)
        letter = (nickname.strip() or "?")[0].upper()
        p.setFont(theme.font("kai", int(r * 0.95)))
        p.setPen(theme.color("chalk"))
        p.drawText(QRectF(c.x() - r, c.y() - r * 1.02, 2 * r, 2 * r), Qt.AlignCenter, letter)
    p.setPen(QPen(accent, max(2.0, px / 36)))
    p.drawPath(path)
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def app_icon(theme: Theme) -> QIcon:
    theme = theme.hud()  # 程序图标不随深浅模式变，也不随界面配色变
    theme.palette = replace(ICON_PALETTE, accent=theme.palette.accent)
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(size / 2, size / 2)
        r = size / 2 - max(1.0, size / 32)
        p.fillPath(hex_path(c, r), theme.color("ink"))
        paint_facets(p, c, r, theme.color("accent"), 200)
        p.setPen(QPen(theme.color("brass"), max(1.5, size / 22)))
        p.drawPath(hex_path(c, r))
        p.end()
        icon.addPixmap(pm)
    return icon
