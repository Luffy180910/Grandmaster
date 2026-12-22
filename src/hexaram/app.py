"""桌面程序入口：``hexaram-gui`` 或 ``python -m hexaram``。"""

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
    from hexaram.ui.controller import Controller
    from hexaram.ui.hotkey import GlobalHotkey
    from hexaram.ui.hud import HudManager
    from hexaram.ui.main_window import MainWindow
    from hexaram.ui.overlay import AugmentOverlay
    from hexaram.ui.theme import Theme

    app = QApplication(sys.argv if argv is None else argv)
    app.setApplicationName("海斗助手")
    app.setOrganizationName("HexAram")

    from hexaram.ui.single_instance import SingleInstance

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


def selftest(log_path: str | None = None) -> int:
    """打包后的自检：字体、图片插件、数据、各页面都能正常加载。供 CI 检查裁剪后的安装包。"""
    import json
    import tempfile
    import traceback
    from pathlib import Path

    checks: dict[str, object] = {}
    code = 1
    try:
        from PySide6.QtGui import QImage, QPixmap
        from PySide6.QtWidgets import QApplication

        from hexaram.config import Settings
        from hexaram.data.bundled import bundled_icons_dir
        from hexaram.ui.controller import Controller
        from hexaram.ui.main_window import MainWindow
        from hexaram.ui.overlay import AugmentOverlay
        from hexaram.ui.theme import ASSETS, Theme

        app = QApplication.instance() or QApplication([sys.argv[0]])
        theme = Theme.create()
        theme.apply(app)
        checks["platform"] = app.platformName()
        checks["font_kai"] = theme.fonts.kai == "HexAram Kai"
        # JPEG 解码插件（用户选的头像多半是 JPEG）
        jpg = Path(tempfile.mkdtemp()) / "t.jpg"
        probe = QImage(8, 8, QImage.Format_RGB32)
        probe.fill(0x3366AA)
        probe.save(str(jpg), "JPG")
        checks["jpeg_plugin"] = not QImage(str(jpg)).isNull()
        checks["svg"] = not QImage(str(ASSETS / "chevron.svg")).isNull()
        settings = Settings(data_dir=tempfile.mkdtemp(), auto_update_data=False, auto_update_app=False,
                            ocr_backend="none")
        settings.save = lambda *a, **k: None
        controller = Controller(settings)
        window = MainWindow(controller, AugmentOverlay(theme=theme), theme)
        controller.start()
        checks["dataset"] = controller.dataset is not None and len(controller.dataset.champions) > 100
        # 分段对比在后台读取，等它一会儿
        import time as _time

        deadline = _time.time() + 10
        while controller.band_gaps is None and _time.time() < deadline:
            app.processEvents()
            _time.sleep(0.02)
        bg = controller.band_gaps
        checks["band_gaps"] = bg is not None and sum(len(bg.for_champion(c)) for c in controller.dataset.champions) > 50
        window.show()
        for i in range(4):
            window.show_page(i)
            app.processEvents()
            checks[f"page{i}"] = not window.grab().toImage().isNull()
        # Windows OCR（GitHub 的 Windows 机器只有英文识别，用英文文字检查打包后的组件能否工作）
        if sys.platform == "win32":
            try:
                from PIL import Image, ImageDraw, ImageFont

                from hexaram.vision.ocr import WindowsOcrBackend, ocr_diagnostics

                checks["ocr_diagnostics"] = ocr_diagnostics()
                img = Image.new("RGB", (900, 200), (20, 24, 30))
                font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 48)
                ImageDraw.Draw(img).text((60, 70), "Hello Mayhem", font=font, fill=(240, 230, 200))
                lines = WindowsOcrBackend("en-US").recognize(img)
                checks["winocr"] = any("hello" in ln.text.lower() for ln in lines)

                # 程序里 OCR 在后台线程初始化和识别，这里按同样方式再跑一次
                from concurrent.futures import ThreadPoolExecutor

                with ThreadPoolExecutor(max_workers=2) as pool:
                    backend = pool.submit(WindowsOcrBackend, "en-US").result(timeout=30)
                    lines = pool.submit(backend.recognize, img).result(timeout=30)
                checks["winocr_thread"] = any("hello" in ln.text.lower() for ln in lines)

                # 识别耗时：1080p 游戏窗口的默认截图区域 1613x648、以前放大 1.5 倍的做法、只看卡名那一条。只是记录，失败不影响自检结果
                try:
                    import time as _t

                    from hexaram.vision.scanner import upscale_for

                    region = Image.new("RGB", (1613, 648), (20, 24, 30))
                    d = ImageDraw.Draw(region)
                    small = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 24)
                    for x, text in ((120, "Hello Mayhem"), (660, "Second Card"), (1200, "Third Option")):
                        d.text((x, 300), text, font=small, fill=(240, 230, 200))
                        d.text((x, 360), "some longer description text here", font=small, fill=(180, 180, 180))
                    eng = WindowsOcrBackend("en-US")
                    timing = {}
                    for label, im in (
                        ("full_1080p", region.resize((int(1613 * upscale_for(1080)), int(648 * upscale_for(1080))))),
                        ("full_old_x1.5", region.resize((2419, 972))),
                        ("strip", region.crop((0, 270, 1613, 350))),
                    ):
                        best = 1e9
                        for _ in range(3):
                            t0 = _t.perf_counter()
                            eng.recognize(im)
                            best = min(best, (_t.perf_counter() - t0) * 1000)
                        timing[label] = round(best)
                    checks["ocr_ms"] = timing
                except Exception as exc:  # noqa: BLE001
                    checks["ocr_ms"] = {"error": f"{exc.__class__.__name__}: {exc}"}
            except Exception:
                checks["winocr"] = False
                checks["winocr_error"] = traceback.format_exc()

        # 悬浮面板
        from hexaram.engine import build_advice
        from hexaram.ui.hud import HudManager
        from hexaram.vision.capture import Rect, WindowInfo

        hud = HudManager(controller, theme, window.icons,
                         window_finder=lambda _cls: WindowInfo(Rect(0, 0, 1280, 720), True))
        ds = controller.dataset
        if ds is not None:
            ids = [c.id for c in sorted(ds.champions.values(), key=lambda c: -c.games)[:4]]
            advice = controller.advisor.advise(ids[0], ids[1:3], ids[3:], rerolls_remaining=1)
            checks["hud_champ"] = hud.champ.set_advice(advice) and not hud.champ.grab().isNull()
            build = build_advice(ds, ids[0], (), (), controller.model)
            checks["hud_build"] = hud.build.set_advice(build, ds.champion_name(ids[0])) and not hud.build.grab().isNull()
        hud.close()
        icons = bundled_icons_dir()
        if icons is not None:
            first = next(iter(sorted(icons.glob("*.png"))), None)
            checks["icon_png"] = first is not None and not QPixmap(str(first)).isNull()
        controller.shutdown()
        window.close()
        code = 0 if all(v for k, v in checks.items() if k not in ("platform", "ocr_diagnostics")) else 1
    except Exception:
        checks["error"] = traceback.format_exc()
    if log_path:
        Path(log_path).write_text(json.dumps(checks, ensure_ascii=False, indent=1), encoding="utf-8")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
