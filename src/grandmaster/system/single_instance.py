"""只允许开一个 Grandmaster。

开两个会抢同一个更新锁（Velopack 下载更新时要独占），热键也只能注册一次。
第二次打开时把已经开着的窗口叫到前面，然后自己退出。
"""

from __future__ import annotations

import getpass
from typing import Callable

from PySide6.QtCore import QObject
from PySide6.QtNetwork import QLocalServer, QLocalSocket


def server_name() -> str:
    try:
        user = getpass.getuser()
    except Exception:  # noqa: BLE001
        user = "user"
    return f"HaidouAssistant-{user}"  # 沿用最早的名字，更新或换管理员身份重开时旧版和新版才能认出彼此


class SingleInstance(QObject):
    def __init__(self, name: str | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.name = name or server_name()
        self.server: QLocalServer | None = None
        self._on_activate: Callable[[], None] | None = None

    def already_running(self, timeout_ms: int = 300) -> bool:
        """已经有一个在运行时通知它显示窗口，返回 True；否则开始监听，返回 False。"""
        sock = QLocalSocket()
        sock.connectToServer(self.name)
        if sock.waitForConnected(timeout_ms):
            sock.write(b"show")
            sock.flush()
            sock.waitForBytesWritten(timeout_ms)
            sock.disconnectFromServer()
            return True
        QLocalServer.removeServer(self.name)  # 上次异常退出留下的
        self.listen()
        return False

    def listen(self) -> None:
        """占住位置，等第二次打开时来叫。"""
        self.server = QLocalServer(self)
        # 不设的话，用管理员身份开着时，平常身份打开的第二个连不上它，会以为没开着
        self.server.setSocketOptions(QLocalServer.UserAccessOption)
        self.server.newConnection.connect(self._activate)
        self.server.listen(self.name)

    def release(self) -> None:
        """让出位置。换成管理员身份重新打开之前用，不然新开的那个会以为已经有一个，自己退出。"""
        if self.server is not None:
            self.server.close()
            self.server.deleteLater()
            self.server = None

    def on_activate(self, fn: Callable[[], None]) -> None:
        self._on_activate = fn

    def _activate(self) -> None:
        if self.server is None:
            return
        conn = self.server.nextPendingConnection()
        if conn is not None:
            conn.disconnectFromServer()
        if self._on_activate is not None:
            self._on_activate()
