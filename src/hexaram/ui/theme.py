"""视觉主题：配色、字体、样式表和几个共用的绘制函数。

设计思路：「墨蓝 + 六边形晶面」。底色是偏蓝的深石板色，适合和游戏一起开着；
六边形来自「海克斯」本身，晶面线条让头像和档位徽章像一块切割过的晶体。
强调色默认取 3Blue1Brown 的蓝，「推荐」统一用黄铜色，可在设置里换强调色。

字体分工：
- HexAram Kai（霞鹜文楷的子集，OFL）：只用在昵称、签名和每页那句「结论」上；
- 微软雅黑 UI：正文和表格；
- Bahnschrift（Windows 自带）：胜率、Δ、档位字母等数字。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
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

ACCENTS: dict[str, str] = {
    "三蓝": "#58C4DD",
    "黄铜": "#D4A35E",
    "青绿": "#5CD0B3",
    "珊瑚": "#E57A6E",
    "紫晶": "#A48BE0",
}
DEFAULT_ACCENT = ACCENTS["三蓝"]

TIER_COLORS: dict[str, str] = {
    "S": "#F4C55B",
    "A": "#E59A5C",
    "B": "#9CC3A0",
    "C": "#8A9DB0",
    "D": "#5B6B7D",
}


@dataclass
class Palette:
    ink: str = "#131C27"  # 窗口底色
    deck: str = "#182433"  # 侧栏
    panel: str = "#1D2B3C"  # 卡片、输入框
    line: str = "#2A3A4D"  # 输入框、按钮的描边
    hair: str = "#1F2C3B"  # 分隔线（比描边更淡）
    chalk: str = "#E6EDF2"  # 主要文字
    fog: str = "#8A9DB0"  # 次要文字
    dim: str = "#5B6B7D"  # 更弱的文字
    brass: str = "#D4A35E"  # 推荐
    up: str = "#5CD0B3"  # 正向
    down: str = "#E57A6E"  # 负向
    accent: str = DEFAULT_ACCENT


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

    # ------------------------------------------------------------------ 字体
    @classmethod
    def create(cls, accent: str | None = None) -> "Theme":
        theme = cls()
        if accent and QColor(accent).isValid():
            theme.palette.accent = accent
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
        if name == "brass" and QColor(self.palette.accent).name().lower() == self.palette.brass.lower():
            return QColor(TIER_COLORS["S"])  # 强调色选了黄铜时，「推荐」改用金色以便区分
        return QColor(getattr(self.palette, name))

    def tier_color(self, tier: str) -> QColor:
        return QColor(TIER_COLORS.get(tier, TIER_COLORS["D"]))

    def delta_color(self, delta_pp: float | None) -> QColor:
        if delta_pp is None or abs(delta_pp) < 0.05:
            return self.color("fog")
        return self.color("up") if delta_pp > 0 else self.color("down")

    # ------------------------------------------------------------------ 应用到程序
    def qpalette(self) -> QPalette:
        p = self.palette
        pal = QPalette()
        for role, value in (
            (QPalette.Window, p.ink), (QPalette.WindowText, p.chalk), (QPalette.Base, p.panel),
            (QPalette.AlternateBase, p.deck), (QPalette.Text, p.chalk), (QPalette.Button, p.panel),
            (QPalette.ButtonText, p.chalk), (QPalette.ToolTipBase, p.panel), (QPalette.ToolTipText, p.chalk),
            (QPalette.Highlight, p.accent), (QPalette.HighlightedText, p.ink), (QPalette.PlaceholderText, p.dim),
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
        check = (ASSETS / "check.svg").as_posix()
        chevron = (ASSETS / "chevron.svg").as_posix()
        accent_soft = QColor(p.accent)
        accent_soft.setAlpha(46)
        soft = f"rgba({accent_soft.red()},{accent_soft.green()},{accent_soft.blue()},{accent_soft.alpha()})"
        return f"""
QWidget {{ color: {p.chalk}; }}
QMainWindow, #page {{ background: {p.ink}; }}
#sidebar {{ background: {p.deck}; }}
QLabel {{ background: transparent; }}
QLabel[role="title"] {{ font-size: 20px; font-weight: 600; }}
QLabel[role="muted"] {{ color: {p.fog}; }}
QLabel[role="faint"] {{ color: {p.dim}; font-size: 12px; }}
QLabel[role="section"] {{ color: {p.fog}; font-size: 13px; font-weight: 600; padding-top: 10px; }}
QLabel a {{ color: {p.accent}; }}

QFrame#card {{ background: {p.panel}; border: 1px solid transparent; border-radius: 10px; }}
QFrame#card[best="true"] {{ border: 1px solid {p.brass}; }}
QFrame#empty {{ border: none; }}
QFrame#rule {{ background: {p.hair}; max-height: 1px; min-height: 1px; border: none; }}

QPushButton {{
    background: transparent; border: 1px solid {p.line}; border-radius: 6px;
    padding: 6px 14px; color: {p.chalk};
}}
QPushButton:hover {{ border-color: {p.accent}; color: {p.accent}; }}
QPushButton:pressed {{ background: {soft}; }}
QPushButton:focus {{ border-color: {p.accent}; }}
QPushButton[kind="primary"] {{ background: {p.accent}; color: {p.ink}; border: none; font-weight: 600; }}
QPushButton[kind="primary"]:hover {{ background: {QColor(p.accent).lighter(112).name()}; color: {p.ink}; }}
QPushButton[kind="link"] {{ background: transparent; border: none; color: {p.fog}; padding: 2px 4px; }}
QPushButton[kind="link"]:hover {{ color: {p.accent}; }}
QPushButton[kind="seg"] {{ border-radius: 0px; padding: 5px 16px; color: {p.fog}; border-color: {p.hair}; }}
QPushButton[kind="seg"]:hover {{ color: {p.chalk}; }}
QPushButton[kind="seg"]:checked {{ background: {soft}; color: {p.chalk}; border-color: {p.accent}; }}

QLineEdit, QComboBox, QDoubleSpinBox {{
    background: {p.panel}; border: 1px solid transparent; border-radius: 6px;
    padding: 6px 10px; selection-background-color: {p.accent}; selection-color: {p.ink};
}}
QLineEdit:hover, QComboBox:hover, QDoubleSpinBox:hover {{ border-color: {p.line}; }}
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus {{ border-color: {p.accent}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url("{chevron}"); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{
    background: {p.panel}; border: 1px solid {p.line};
    selection-background-color: {soft}; selection-color: {p.chalk}; outline: none;
}}
QCheckBox {{ spacing: 10px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid {p.line}; border-radius: 4px; background: {p.panel}; }}
QCheckBox::indicator:checked {{ background: {p.accent}; border-color: {p.accent}; image: url("{check}"); }}
QCheckBox:focus {{ outline: none; }}

QTableWidget, QListWidget {{
    background: transparent; border: none; gridline-color: transparent;
    selection-background-color: {soft}; selection-color: {p.chalk}; outline: none;
}}
QTableWidget::item {{ padding: 5px 8px; border-bottom: 1px solid {p.hair}; }}
QListWidget::item {{ padding: 6px 4px; border-bottom: 1px solid {p.hair}; }}
QHeaderView {{ background: {p.ink}; }}
QHeaderView::section {{
    background: {p.ink}; color: {p.dim}; border: none; border-bottom: 1px solid {p.hair};
    padding: 6px 8px; font-size: 12px;
}}
QTableCornerButton::section {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p.line}; border-radius: 3px; min-height: 30px; }}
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
        p.setClipPath(path)
        p.drawImage(QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r), image)
        p.setClipping(False)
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
