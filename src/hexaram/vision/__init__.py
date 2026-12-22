"""截屏识别选海克斯的界面。

``cards`` 找卡框、定位置 → ``ink`` 把卡名处理清楚 → ``ocr`` 读字 → ``reader`` + ``matcher`` 定名字，由 ``scanner`` 串起来。
``debug`` 保存排查截图。什么时候看由 :mod:`hexaram.services.scan_policy` 决定，看到之后显示什么由
:mod:`hexaram.services.card_tracker` 决定。
"""
