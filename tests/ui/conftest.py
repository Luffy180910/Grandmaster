"""界面测试共用：每个测试结束后真正删掉它开的窗口。

只关不删的话，窗口会越积越多，后面每次换主题都要把它们全部重画一遍，整套测试会慢好几倍。
"""

import gc

import pytest


@pytest.fixture(autouse=True)
def delete_windows():
    yield
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication

    if QApplication.instance() is None:
        return
    for widget in QApplication.topLevelWidgets():
        if widget.parent() is None:  # 下拉列表这种跟着窗口的，窗口删掉时一起删，单独删会删两次
            widget.close()
            widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    gc.collect()
