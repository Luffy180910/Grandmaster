"""启动桌面程序：``hexaram-gui`` 或 ``python -m hexaram``。"""

from __future__ import annotations

import os
import sys


def main(argv: list[str] | None = None) -> int:
    try:
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication, QMessageBox
    except ImportError:
        print('缺少界面依赖，请运行：pip install "hex-aram-assistant[gui,winocr]"', file=sys.stderr)
        return 1

    from hexaram.config import Settings
    from hexaram.services.controller import Controller
    from hexaram.system.hotkey import GlobalHotkey
    from hexaram.system.single_instance import SingleInstance
    from hexaram.ui.ingame.hud import HudManager
    from hexaram.ui.ingame.overlay import AugmentOverlay
    from hexaram.ui.theme import Theme
    from hexaram.ui.window import MainWindow

    app = QApplication(sys.argv if argv is None else argv)
    app.setApplicationName("海斗助手")
    app.setOrganizationName("HexAram")

    single = SingleInstance()
    if single.already_running():
        return 0  # 已经开着一个，让它显示出来

    settings = Settings.load()
    theme = Theme.create(settings.accent, settings.appearance)
    theme.apply(app)
    controller = Controller(settings)
    overlay = AugmentOverlay(settings.overlay_offset_y, theme)
    window = MainWindow(controller, overlay, theme)
    hud = HudManager(controller, theme, window.icons)
    window.hud = hud

    hotkeys = [
        GlobalHotkey(settings.hotkey, controller.hotkeyPressed.emit),
        GlobalHotkey(settings.hud_build_hotkey, hud.toggleRequested.emit),
    ]
    for hk in hotkeys:
        try:
            if not hk.start() and sys.platform == "win32":
                window.statusBar().showMessage(hk.error or "热键注册失败", 8000)
        except ValueError as exc:
            QMessageBox.warning(window, "热键设置有误", str(exc))

    def bring_to_front() -> None:
        window.showNormal()
        window.raise_()
        window.activateWindow()

    single.on_activate(bring_to_front)

    # 先把窗口显示出来，再读数据、连客户端，打开程序时不会干等
    window.show()
    QTimer.singleShot(0, controller.start)
    code = app.exec()
    for hk in hotkeys:
        hk.stop()
    hud.close()
    controller.shutdown()  # 有下载好的更新时，这里让 Velopack 在本程序退出后安装
    # 不等后台线程（例如卡在联网上的请求）结束，立刻退出。Velopack 要等本进程退出才开始安装，
    # 进程拖着不退的话，再次打开程序会和正在进行的安装撞在一起
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except Exception:  # noqa: BLE001
            pass
    os._exit(code)
