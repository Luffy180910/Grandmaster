"""配色：深色和浅色两套，强调色、档位色、稀有度色。

颜色分工：麦秆黄只表示「推荐」，绿 / 红只表示胜率变高 / 变低，强调色（设置里可换）只用在当前位置和按钮上。
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtGui import QColor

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


# 云顶弈子的费用（和游戏里的边框一致）：深色模式、浅色模式
COST_COLORS = {1: ("#8C9BA8", "#7A8894"), 2: ("#4FB389", "#2C8A62"), 3: ("#5A9BE0", "#2F6FB5"), 4: ("#C06FD6", "#9A3FB4"),
               5: ("#E2B45A", "#A06E08"), 7: ("#EE7F7F", "#C04545")}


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


DARK = Palette()
LIGHT = Palette(
    ink="#F1F5F8", deck="#E4ECF1", panel="#FFFFFF", line="#C3D0D9", hair="#DBE4EA",
    chalk="#15212C", fog="#4C5D6B", dim="#5B6977", brass="#895E07", up="#107557", down="#B63E2D",
    accent=ACCENT_PAIRS["三蓝"][1],
)


# 程序图标专用的底色，不要跟着界面配色一起改：图标会写进「海斗助手_ExecutionStub.exe」，这个文件一变，
# Velopack 就生成不出增量包，大家只能下载完整包。非改不可时，改完要运行 packaging/make_icon.py
ICON_PALETTE = Palette(ink="#131C27", deck="#182433", brass="#D4A35E")


def accent_for(accent: str, mode: str) -> str:
    """设置里的强调色（深色模式的色值）→ 当前模式下实际用的色值。"""
    if mode != "light":
        return accent
    for dark, light in ACCENT_PAIRS.values():
        if dark.lower() == accent.lower():
            return light
    return QColor(accent).darker(150).name()
