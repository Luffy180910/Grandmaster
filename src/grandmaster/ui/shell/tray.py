"""系统托盘（隐藏栏）：点关闭按钮时藏进托盘继续在后台运行，双击回到窗口，右键可退出。"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QMenu, QSystemTrayIcon, QWidget

from grandmaster.config import Settings
from grandmaster.ui.theme import app_icon


class Tray(QObject):
    """管理主窗口的系统托盘图标与关闭拦截。系统没有托盘（例如无头测试环境）时自动退化为普通关闭。"""

    def __init__(self, window: QWidget, settings: Settings, on_quit: Callable[[], None],
                 available: bool | None = None) -> None:
        super().__init__(window)
        self.window = window
        self.settings = settings
        self._on_quit = on_quit
        self._quitting = False
        self._notified = False
        self.available = QSystemTrayIcon.isSystemTrayAvailable() if available is None else available

        self.menu = QMenu(window)
        self.act_show = self.menu.addAction("显示主窗口")
        self.act_show.triggered.connect(self.show_window)
        self.menu.addSeparator()
        self.act_quit = self.menu.addAction("退出")
        self.act_quit.triggered.connect(self.quit_app)

        self.icon = QSystemTrayIcon(app_icon(), self)
        self.icon.setToolTip("Grandmaster")
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self._on_activated)

        window.installEventFilter(self)
        if self.available:
            self.icon.show()

    def show_window(self) -> None:
        self.window.showNormal()
        self.window.raise_()
        self.window.activateWindow()

    def prepare_quit(self) -> None:
        """退出前隐藏托盘图标，避免 os._exit 后在 Windows 隐藏栏里残留幽灵图标。"""
        self._quitting = True
        if self.icon.isVisible():
            self.icon.hide()

    def quit_app(self) -> None:
        self.prepare_quit()
        self._on_quit()

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show_window()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if watched is self.window and event.type() == QEvent.Type.Close:
            if not self._quitting and self.settings.close_to_tray and self.available:
                event.ignore()
                self.window.hide()
                if not self._notified:
                    self._notified = True
                    self.icon.showMessage("Grandmaster", "已放进系统托盘，点击图标可回到窗口，右键点「退出」关闭。",
                                          app_icon(), 3000)
                return True
            self.prepare_quit()
            self._on_quit()
        return super().eventFilter(watched, event)
