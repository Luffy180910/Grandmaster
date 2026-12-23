"""界面分大乱斗和云顶两个模式，各有自己的页面；设置两边共用。加页面时改这里和 ``window.py`` 里造页面的地方。"""

from __future__ import annotations

ARAM, TFT = "aram", "tft"
MODE_NAMES = {ARAM: "大乱斗", TFT: "云顶"}

HEROES, AUGMENTS, BUILDS, TFT_COMPS, TFT_UNITS, TFT_ITEMS, TFT_AUGMENTS, TFT_GAMES, SETTINGS = range(9)  # 页面编号
MODE_PAGES = {ARAM: (HEROES, AUGMENTS, BUILDS), TFT: (TFT_COMPS, TFT_UNITS, TFT_ITEMS, TFT_AUGMENTS, TFT_GAMES)}  # 第一个是切过来时打开的
