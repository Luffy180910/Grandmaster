"""视觉主题：Paper Terminal 设计系统在桌面程序里的样子。

暖色的纸、墨色的字、等宽字体写的标签。层次来自换字体和墨色深浅，不来自色块、投影和圆角。
颜色在 ``palette``，字体和字号在 ``fonts``，画线、画格子的在 ``shapes`` 和 ``pixels``，动效在 ``motion``。

两套外观：浅色是纸底墨字，深色反过来。叠在游戏画面上的提示始终用深色（见 :meth:`Theme.hud`）。
"""

from grandmaster.ui.theme.app_icon import app_icon
from grandmaster.ui.theme.assets import ASSETS
from grandmaster.ui.theme.emblem import paint_avatar, resolve_avatar
from grandmaster.ui.theme.palette import ACCENTS, MODES
from grandmaster.ui.theme.theme import Theme
from grandmaster.ui.theme.titlebar import style_titlebar

__all__ = ["ACCENTS", "ASSETS", "MODES", "Theme", "app_icon", "paint_avatar", "resolve_avatar", "style_titlebar"]
