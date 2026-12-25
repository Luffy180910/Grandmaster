"""字体和字号。样式的名字照 Paper Terminal 设计系统，只有两个家族：

- 无衬线（Hanken Grotesk）：读的东西，标题、正文、名字；
- 等宽（JetBrains Mono）：标签、数字、日期、分区标题。
两个都只有拉丁字母和数字，中文落到系统的黑体。分层靠换字体和墨色深浅，不靠放大和加粗。

设计稿是网页，根字号 18px；桌面窗口一屏要放的东西多，大于 15px 的按 16/18 缩一号，更小的保持原样。
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtGui import QFont, QFontDatabase

from grandmaster.ui.theme.assets import ASSETS

SANS, MONO = "Hanken Grotesk", "JetBrains Mono"
FILES = ("HankenGrotesk-Regular", "HankenGrotesk-Medium", "HankenGrotesk-SemiBold", "JetBrainsMono-Regular", "JetBrainsMono-Medium")
CHINESE = ("Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", "Noto Sans SC", "Noto Sans CJK SC")


@dataclass(frozen=True)
class Style:
    family: str
    px: int
    weight: int = 400
    spacing: float = 0.0  # 字距，占字号的百分之几


STYLES: dict[str, Style] = {
    "article-title": Style(SANS, 30, 500),  # 每页那句结论
    "feature-title": Style(SANS, 22, 500),  # 卡片、弈子、当前英雄的名字
    "lead": Style(SANS, 15),  # 结论下面的补充
    "row-title": Style(SANS, 15),  # 一行里最主要的名字
    "cell": Style(SANS, 14),  # 表格里的字、正文
    "strong": Style(SANS, 14, 600),
    "note": Style(SANS, 13),  # 说明和页尾
    "small": Style(SANS, 12),  # 图标下面的名字、一行里的第二行
    "wordmark": Style(MONO, 24),  # 侧栏的昵称
    "section-label": Style(MONO, 16),  # 分区标题
    "stat": Style(MONO, 22),
    "data": Style(MONO, 14),  # 数字
    "chrome": Style(MONO, 13, 400, 2),  # 导航、标签页
    "fig-meta": Style(MONO, 12, 400, 3),  # 表头、小标签
    "micro": Style(MONO, 11, 400, 2),
}


@dataclass(frozen=True)
class Fonts:
    sans: str = SANS
    mono: str = MONO
    chinese: str = "Sans Serif"


def load() -> Fonts:
    """装上自带的字体，挑出这台电脑上的中文字体。"""
    known = set(QFontDatabase.families())
    if not {SANS, MONO} <= known:
        for name in FILES:
            QFontDatabase.addApplicationFont(str(ASSETS / f"{name}.ttf"))
        known = set(QFontDatabase.families())
    chinese = next((name for name in CHINESE if name in known), "Sans Serif")
    return Fonts(SANS if SANS in known else chinese, MONO if MONO in known else chinese, chinese)


def make(fonts: Fonts, style: str, px: int | None = None, weight: int | None = None) -> QFont:
    """一种样式的字体。只有确实要和别处不一样时才给 px 和 weight。"""
    s = STYLES[style]
    font = QFont()
    font.setFamilies([fonts.mono if s.family == MONO else fonts.sans, fonts.chinese])
    font.setPixelSize(px or s.px)
    font.setWeight(QFont.Weight(weight or s.weight))
    if s.spacing:
        font.setLetterSpacing(QFont.PercentageSpacing, 100 + s.spacing)
    font.setHintingPreference(QFont.PreferNoHinting)
    return font


def css(fonts: Fonts, style: str) -> str:
    """同一种样式，写成样式表里的几条。"""
    s = STYLES[style]
    family = fonts.mono if s.family == MONO else fonts.sans
    return (f'font-family: "{family}", "{fonts.chinese}"; font-size: {s.px}px; font-weight: {s.weight}; '
            f"letter-spacing: {s.px * s.spacing / 100:.2f}px;")
