"""视觉主题。

设计思路：「海克斯就是六边形」。英雄、海克斯、头像、档位全部放在六边形里，首页是英雄头像拼成的蜂窝；
其余部分保持安静：没有多余的框线，靠留白和字号分层次。

两套配色：「深色」适合和游戏一起开着，「浅色」取自嚎哭深渊的冰面。叠在游戏画面上的提示始终用深色
（见 :meth:`Theme.hud`）。
"""

from hexaram.ui.theme.assets import ASSETS
from hexaram.ui.theme.emblem import app_icon, avatar_pixmap, resolve_avatar
from hexaram.ui.theme.palette import ACCENTS, MODES
from hexaram.ui.theme.shapes import fill_with_pixmap, hex_path, paint_facets, paint_tier_badge
from hexaram.ui.theme.theme import Theme
from hexaram.ui.theme.titlebar import style_titlebar

__all__ = [
    "ACCENTS", "ASSETS", "MODES", "Theme", "app_icon", "avatar_pixmap", "fill_with_pixmap", "hex_path",
    "paint_facets", "paint_tier_badge", "resolve_avatar", "style_titlebar",
]
