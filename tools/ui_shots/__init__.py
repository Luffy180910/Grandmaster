"""``tools/render_ui.py`` 要画的图。

- ``stage``    开窗口、换页、截图，等版面排好再截
- ``aram``     大乱斗的每一页；编的对局、战绩在 ``aram_data``
- ``tft``      云顶的每一页；编的对局在 ``tft_data``
- ``settings``  设置页
- ``ingame``   叠在客户端和游戏上的面板、桌宠
- ``cramped``  找出放不下的文字
- ``before``   改之前是什么样：从 main 分出来的那一刻，用同一份数据画一遍
- ``compare``  和以前那次比，哪几张变了

加一页就在 ``aram`` 或 ``tft`` 里加一行 ``stage.shot(名字, 页面)``。
"""
