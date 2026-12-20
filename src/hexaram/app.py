"""桌面程序入口：``hexaram-gui`` 或 ``python -m hexaram``。"""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox
    except ImportError:
        print('缺少界面依赖，请运行：pip install "hex-aram-assistant[gui,winocr]"', file=sys.stderr)
        return 1

    from hexaram.config import Settings
    from hexaram.ui.controller import Controller
    from hexaram.ui.hotkey import GlobalHotkey
    from hexaram.ui.main_window import MainWindow
    from hexaram.ui.overlay import AugmentOverlay
    from hexaram.ui.theme import Theme

    app = QApplication(sys.argv if argv is None else argv)
    app.setApplicationName("海斗助手")
    app.setOrganizationName("HexAram")

    settings = Settings.load()
    theme = Theme.create(settings.accent)
    theme.apply(app)
    controller = Controller(settings)
    overlay = AugmentOverlay(settings.overlay_offset_y, theme)
    window = MainWindow(controller, overlay, theme)

    hotkey = GlobalHotkey(settings.hotkey, controller.hotkeyPressed.emit)
    try:
        if not hotkey.start() and sys.platform == "win32":
            window.statusBar().showMessage(hotkey.error or "热键注册失败", 8000)
    except ValueError as exc:
        QMessageBox.warning(window, "热键设置有误", str(exc))

    controller.start()
    window.show()
    code = app.exec()
    hotkey.stop()
    controller.shutdown()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
