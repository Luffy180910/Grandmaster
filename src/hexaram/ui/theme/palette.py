"""颜色。名字和数值照 Paper Terminal 设计系统的 tokens.json，设计改了就对着改这里。

暖色的纸、墨色的字、一个强调色。层次靠墨的深浅，不靠色块：
- 纸：整页只铺 ``bg``；分隔只用一条 ``line-soft``。
- 墨：标题和当前项 ``ink``，正文 ``ink-2``，小字 ``fig-cap-ink``。``ink-3`` 画控件的边和图表，浅色下不够写小字；
  ``ink-4`` 只做装饰。
- 强调色 ``accent``（设置里可换）一屏一处，只给推荐的那一个。按钮和当前页都只用墨色。
- 胜率变高、变低用 ``diff-add``、``diff-del``，数字前面一定带加减号，不能只靠红绿分。
- 档位、稀有度、费用不用颜色分：档位看墨的深浅，稀有度写字，费用画小格子。
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtGui import QColor

MODES = {"light": "浅色", "dark": "深色"}

LIGHT: dict[str, str] = {
    "bg": "#faf9f5",
    "bg-raised": "#f1efe8",
    "panel": "#f2f0ea",  # 头像底
    "panel-2": "#edeae2",  # 下拉菜单、悬停提示
    "ink": "#141413",
    "ink-2": "#4c4b45",
    "ink-3": "#7b7a72",
    "ink-4": "#a8a69d",
    "fig-cap-ink": "#73726b",
    "invert": "#141413",  # 实心按钮、实心标签，上面的字用 bg
    "line": "#14141338",  # 独立浮着的面板的外框
    "line-soft": "#1414131c",
    "hover-row": "#1414130d",
    "space-dot": "#87867f",
    "diff-add": "#3e7a3e",
    "diff-del": "#a04545",
}

DARK: dict[str, str] = {
    "bg": "#141413",
    "bg-raised": "#1a1a18",
    "panel": "#161514",
    "panel-2": "#121110",
    "ink": "#faf9f5",
    "ink-2": "#b0aea5",
    "ink-3": "#87867f",
    "ink-4": "#5e5d59",
    "fig-cap-ink": "#87867f",
    "invert": "#faf9f5",
    "line": "#faf9f529",
    "line-soft": "#faf9f517",
    "hover-row": "#faf9f50b",
    "space-dot": "#87867f",
    "diff-add": "#9ac29a",
    "diff-del": "#c29a9a",
}

# 两种外观都一样的
FIXED = {
    "tile-ink": "#faf9f5",  # tile 方块上的图标和字
    "shade": "#1e1d1b",  # 海克斯图标是浅色线条，垫在这种深色底上才看得清
}


@dataclass(frozen=True)
class Brand:
    """一种强调色：深色外观、浅色外观各用哪个。方块的底色 ``tile`` 两种外观都用浅色外观的那个。"""

    dark: str
    light: str


# 设置里存的是深色外观的色值。第一个是默认的，取自设计系统的吉祥物墨点
BRANDS: dict[str, Brand] = {
    "墨蓝": Brand("#7198CA", "#4D74A8"),
    "三蓝": Brand("#58C4DD", "#10708B"),
    "黄铜": Brand("#D4A35E", "#88601A"),
    "青绿": Brand("#5CD0B3", "#127460"),
    "珊瑚": Brand("#E57A6E", "#B34133"),
    "紫晶": Brand("#A48BE0", "#6A4DBE"),
}
ACCENTS: dict[str, str] = {name: brand.dark for name, brand in BRANDS.items()}
DEFAULT_ACCENT = ACCENTS["墨蓝"]


def brand_for(accent: str) -> Brand:
    """设置里的强调色 → 两种外观各用哪个。不在上面的颜色就自己调深一点。"""
    for brand in BRANDS.values():
        if brand.dark.lower() == accent.lower():
            return brand
    return Brand(accent, QColor(accent).darker(150).name())


def tokens(mode: str, accent: str) -> dict[str, str]:
    """一套外观的全部颜色。"""
    brand = brand_for(accent)
    return {**(DARK if mode == "dark" else LIGHT), **FIXED,
            "accent": brand.dark if mode == "dark" else brand.light, "tile": brand.light}


def parse(value: str) -> QColor:
    """``#rrggbb`` 或 ``#rrggbbaa``（网页的写法，透明度在最后；Qt 自己认的是放在最前）。"""
    color = QColor(value[:7])
    if len(value) == 9:
        color.setAlpha(int(value[7:], 16))
    return color
