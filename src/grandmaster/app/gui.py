"""启动桌面程序：``grandmaster-gui`` 或 ``python -m grandmaster``。"""

from __future__ import annotations

import os
import sys


def reopen_as_admin(single) -> bool:
    """用管理员身份再打开一个，返回打开了没有。先让出位置，玩家没同意就再占回来。"""
    from grandmaster.system.elevation import open_as_admin

    single.release()
    if open_as_admin():
        return True
    single.listen()
    return False


def main(argv: list[str] | None = None) -> int:
    try:
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication, QMessageBox
    except ImportError:
        print('缺少界面依赖，请运行：pip install "grandmaster[gui,winocr]"', file=sys.stderr)
        return 1

    from grandmaster.config import Settings
    from grandmaster.services.controller import Controller
    from grandmaster.services.feedback import log_dir
    from grandmaster.services.feedback_state import follow
    from grandmaster.system import log, uninstall
    from grandmaster.system.elevation import is_admin
    from grandmaster.system.hotkey import GameHotkeys
    from grandmaster.system.single_instance import SingleInstance
    from grandmaster.system.windows import CLIENT_WINDOW_CLASS, GAME_WINDOW_CLASS, TFT_WINDOW_CLASS
    from grandmaster.ui.ingame.feedback import FeedbackHud
    from grandmaster.ui.ingame.hud import HudManager
    from grandmaster.ui.ingame.overlay import AugmentOverlay
    from grandmaster.ui.ingame.tft.pet import PetHud
    from grandmaster.ui.theme import Theme
    from grandmaster.ui.window import MainWindow
    from grandmaster.version import version_text

    app = QApplication(sys.argv if argv is None else argv)
    app.setApplicationName("Grandmaster")
    app.setOrganizationName("Grandmaster")

    single = SingleInstance()
    if single.already_running():
        return 0  # 已经开着一个，让它显示出来

    settings = Settings.load()
    if settings.run_as_admin and sys.platform == "win32" and not is_admin() and reopen_as_admin(single):
        return 0
    log.start(log_dir())  # 确定只有这一个在跑以后才开始写，免得两个写同一个文件
    log.log.info("打开了 %s", version_text())
    theme = Theme.create(settings.accent, settings.appearance)
    theme.apply(app)
    controller = Controller(settings)
    follow(controller)
    overlay = AugmentOverlay(settings.overlay_offset_y, theme)
    window = MainWindow(controller, overlay, theme)
    hud = HudManager(controller, theme, window.icons)
    window.hud = hud
    pet = PetHud(controller, theme)
    window.settings_page.petChanged.connect(pet.apply)
    window.settings_page.petTried.connect(pet.demo)

    note = FeedbackHud(controller.feedback, theme)

    hotkeys, in_game = GameHotkeys(), (GAME_WINDOW_CLASS,)
    for spec, action, windows in (
            (settings.hotkey, controller.hotkeyPressed.emit, in_game),
            (settings.hud_build_hotkey, hud.toggleRequested.emit, in_game),
            (settings.feedback_hotkey, controller.feedback.hotkeyPressed.emit, (GAME_WINDOW_CLASS, CLIENT_WINDOW_CLASS, TFT_WINDOW_CLASS))):
        try:
            hotkeys.add(spec, action, windows)
        except ValueError as exc:
            QMessageBox.warning(window, "热键设置有误", str(exc))
    hotkeys.start()

    def bring_to_front() -> None:
        window.showNormal()
        window.raise_()
        window.activateWindow()

    single.on_activate(bring_to_front)
    install = True  # 退出时装下载好的新版本

    def switch_to_admin() -> None:
        nonlocal install
        if reopen_as_admin(single):
            install = False  # 新开的那个已经在跑了，这时换文件会撞上；它打开时 Velopack 会自己装
            app.quit()
        else:
            window.statusBar().showMessage("没有换成管理员身份", 5000)

    window.settings_page.adminRequested.connect(switch_to_admin)
    removing: bool | None = None  # 要卸载时，连设置和记录一起删吗

    def leave_for_good(remove_data: bool) -> None:
        nonlocal install, removing
        install, removing = False, remove_data  # 下载好的新版本也不装了，一边装一边卸会撞上
        app.quit()

    window.settings_page.uninstall.requested.connect(leave_for_good)

    # 先把窗口显示出来，再读数据、连客户端，打开程序时不会干等
    window.show()
    QTimer.singleShot(0, controller.start)
    code = app.exec()
    hotkeys.stop()
    hud.close()
    pet.close()
    note.close()
    log.log.info("关掉了")
    controller.shutdown(install)  # 有下载好的更新时，这里让 Velopack 在本程序退出后安装
    if removing is not None and not uninstall.start(removing):
        QMessageBox.warning(None, "没有卸载成", "卸载程序打不开。可以在 Windows 设置的「应用」里找到 Grandmaster 再卸载")
    # 不等后台线程（例如卡在联网上的请求）结束，立刻退出。Velopack 要等本进程退出才开始安装，
    # 进程拖着不退的话，再次打开程序会和正在进行的安装撞在一起
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except Exception:  # noqa: BLE001
            pass
    os._exit(code)
