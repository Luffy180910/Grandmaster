"""界面分大乱斗和云顶两个模式，各有自己的页面；设置两边共用。加页面时改这里和 ``window.py`` 里造页面的地方。"""

from __future__ import annotations

from hexaram.version import for_testing

ARAM, TFT = "aram", "tft"
MODE_NAMES = {ARAM: "大乱斗", TFT: "云顶"}

# 页面编号，和侧栏里的先后没有关系：先后看 MODE_PAGES
HEROES, AUGMENTS, BUILDS, TFT_COMPS, TFT_UNITS, TFT_ITEMS, TFT_AUGMENTS, TFT_GAMES, RECORD, PLAYERS, POST_GAME, SETTINGS, BENCH_TEST = range(13)
MODE_PAGES = {ARAM: (HEROES, AUGMENTS, BUILDS, PLAYERS, POST_GAME, RECORD),
              TFT: (TFT_COMPS, TFT_UNITS, TFT_ITEMS, TFT_AUGMENTS, TFT_GAMES)}  # 第一个是切过来时打开的
if for_testing():
    MODE_PAGES[ARAM] += (BENCH_TEST,)  # 替补席测试只给作者试，正式版里没有这一页
