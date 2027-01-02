"""打包后的自检：字体、图片插件、数据、各页面都能正常加载。CI 用它检查裁剪后的安装包。

运行：``Grandmaster.exe --selftest 结果.json``，全部正常时返回 0。
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
import traceback
from pathlib import Path

INFO_ONLY = ("platform", "ocr_diagnostics")  # 只是记录，不影响结果


def selftest(log_path: str | None = None) -> int:
    checks: dict[str, object] = {}
    code = 1
    try:
        _run(checks)
        code = 0 if all(v for k, v in checks.items() if k not in INFO_ONLY) else 1
    except Exception:
        checks["error"] = traceback.format_exc()
    if log_path:
        Path(log_path).write_text(json.dumps(checks, ensure_ascii=False, indent=1), encoding="utf-8")
    return code


def _run(checks: dict[str, object]) -> None:
    from PySide6.QtGui import QPixmap
    from PySide6.QtNetwork import QSslSocket
    from PySide6.QtWidgets import QApplication

    from grandmaster.config import Settings
    from grandmaster.data.bundled import bundled_augment_texts, bundled_icons_dir
    from grandmaster.services.controller import Controller
    from grandmaster.ui.theme import Theme
    from grandmaster.ui.theme.fonts import MONO, SANS
    from grandmaster.ui.window import MainWindow

    app = QApplication.instance() or QApplication([sys.argv[0]])
    theme = Theme.create()
    theme.apply(app)
    checks["platform"] = app.platformName()
    checks["fonts"] = (theme.fonts.sans, theme.fonts.mono) == (SANS, MONO)
    _check_image_plugins(checks)
    checks["https"] = QSslSocket.supportsSsl()  # 安装包里没有的图标要现下

    settings = Settings(data_dir=tempfile.mkdtemp(), auto_update_data=False, auto_update_app=False, ocr_backend="none")
    settings.save = lambda *a, **k: None
    controller = Controller(settings)
    window = MainWindow(controller, theme)
    controller.start()
    ds = controller.dataset
    checks["dataset"] = ds is not None and len(ds.champions) > 100
    if bundled_augment_texts():  # 新版本的说明拼不出来时，打包脚本不带这份
        checks["augment_texts"] = ds is not None and any(a.text for a in ds.augments.values())
    # 分段对比在后台读取，等它一会儿
    deadline = time.time() + 10
    while controller.data.band_gaps is None and time.time() < deadline:
        app.processEvents()
        time.sleep(0.02)
    gaps = controller.data.band_gaps
    checks["band_gaps"] = gaps is not None and sum(len(gaps.for_champion(c)) for c in ds.champions) > 50
    _check_tft(checks, app, controller.tft)
    window.show()
    for i, page in enumerate(window.all_pages()):
        window.show_page(page)
        app.processEvents()
        checks[f"page{i} {page.name}"] = not window.grab().toImage().isNull()
    if sys.platform == "win32":
        _check_windows_ocr(checks)
    if ds is not None:
        _check_hud(checks, controller, theme, window.icons)
    icons = bundled_icons_dir()
    if icons is not None:
        first = next(iter(sorted(icons.glob("*.png"))), None)
        checks["icon_png"] = first is not None and not QPixmap(str(first)).isNull()
    controller.shutdown()
    window.close()


def _check_tft(checks: dict[str, object], app, tft) -> None:
    """云顶的资料、统计、图标和视觉模型都在安装包里，不联网就能显示。"""
    from grandmaster.data.bundled import bundled_icons_dir, bundled_tft_dir, bundled_tft_vision_model
    from grandmaster.data.icon_urls import icon_file_name

    folder, icons = bundled_tft_dir(), bundled_icons_dir()
    if folder is None:
        checks["tft_bundled"] = not getattr(sys, "frozen", False)  # 源码运行可以没有
        return
    tft.start()
    deadline = time.time() + 10
    while tft.catalog is None and time.time() < deadline:
        app.processEvents()
        time.sleep(0.02)
    c = tft.catalog
    checks["tft_catalog"] = c is not None and len(c.units) > 40
    if (folder / "cdragon.json").is_file():
        cd = getattr(c, "cdragon", None)
        checks["tft_cdragon"] = cd is not None and len(cd.units) >= 40
    if getattr(sys, "frozen", False):
        from grandmaster.engine.tft.battle_sim import available, board_from_units, predict_battle, replay_available, simulate_replay

        board = board_from_units(c, list(c.units)[:2]) if c is not None else None
        checks["tft_sim"] = (
            available()
            and replay_available()
            and board is not None
            and predict_battle(c, board, board, runs=20).runs == 20
            and bool(simulate_replay(c, board, board).frames)
        )
        model = bundled_tft_vision_model()
        if model is not None:
            from PIL import Image

            from grandmaster.data.bundled import bundled_tft_gallery
            from grandmaster.vision.tft.embedder import EMBED_DIM, FG_PATCHES, BoardEmbedder
            from grandmaster.vision.tft.gallery import UnitGallery

            feat = BoardEmbedder(model).embed_one(Image.new("RGB", (64, 72), (80, 120, 160)))
            checks["tft_vision"] = feat is not None and feat.cls_vec.shape == (EMBED_DIM,) and feat.patches.shape == (FG_PATCHES, EMBED_DIM)
            gal_path = bundled_tft_gallery(c.set_no) if c is not None else None
            if gal_path is not None:
                checks["tft_vision_gallery"] = UnitGallery.load(base_path=gal_path).stats()[0] >= 20
    if (folder / "stats").is_dir():  # 国服先换了赛季时，打包脚本会只带资料
        checks["tft_stats"] = bool(tft.by_rank) and all(s.comps and s.items for s in tft.by_rank.values())
    if c is not None and icons is not None:
        urls = {r.icon for rows in (c.units, c.items, c.augments, c.traits) for r in rows.values() if r.icon}
        checks["tft_icons"] = sum((icons / icon_file_name(url)).exists() for url in urls) >= 0.9 * len(urls)


def _check_image_plugins(checks: dict[str, object]) -> None:
    """JPEG（用户选的头像多半是 JPEG）和 SVG 解码插件，还有自带的像素小人和桌宠。"""
    from PySide6.QtGui import QImage

    from grandmaster.ui.theme import ASSETS

    jpg = Path(tempfile.mkdtemp()) / "t.jpg"
    probe = QImage(8, 8, QImage.Format_RGB32)
    probe.fill(0x3366AA)
    probe.save(str(jpg), "JPG")
    checks["jpeg_plugin"] = not QImage(str(jpg)).isNull()
    checks["svg"] = not QImage(str(ASSETS / "chevron-light.svg")).isNull()
    checks["luffy"] = not QImage(str(ASSETS / "luffy.png")).isNull()
    checks["pet"] = not QImage(str(ASSETS / "pet-stand.png")).isNull()


def _check_hud(checks: dict[str, object], controller, theme, icons) -> None:
    """叠在客户端和游戏上的：选人和出装两块面板。"""
    from grandmaster.engine.aram import build_advice
    from grandmaster.geometry import Rect
    from grandmaster.system.windows import WindowInfo
    from grandmaster.ui.ingame.layer import InGameLayer

    data = controller.data
    ingame = InGameLayer(controller, theme, icons, window_finder=lambda _cls: WindowInfo(Rect(0, 0, 1280, 720), True))
    hud = ingame.aram
    ids = [c.id for c in sorted(data.dataset.champions.values(), key=lambda c: -c.games)[:4]]
    advice = data.advisor.advise(ids[0], ids[1:3], ids[3:], rerolls_remaining=1)
    checks["hud_champ"] = hud.champ.set_advice(advice) and not hud.champ.grab().isNull()
    build = build_advice(data.dataset, ids[0], (), (), data.model)
    checks["hud_build"] = hud.build.set_advice(build, data.dataset.champion_name(ids[0])) and not hud.build.grab().isNull()
    ingame.close()


def _check_windows_ocr(checks: dict[str, object]) -> None:
    """GitHub 的 Windows 机器只有英文识别，用英文文字检查打包后的组件能否工作。"""
    try:
        from concurrent.futures import ThreadPoolExecutor

        from PIL import Image, ImageDraw, ImageFont

        from grandmaster.vision.ocr import WindowsOcrBackend, ocr_diagnostics

        checks["ocr_diagnostics"] = ocr_diagnostics()
        img = Image.new("RGB", (900, 200), (20, 24, 30))
        font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 48)
        ImageDraw.Draw(img).text((60, 70), "Hello Mayhem", font=font, fill=(240, 230, 200))
        lines = WindowsOcrBackend("en-US").recognize(img)
        checks["winocr"] = any("hello" in ln.text.lower() for ln in lines)

        # 程序里 OCR 在后台线程初始化和识别，这里按同样方式再跑一次
        with ThreadPoolExecutor(max_workers=2) as pool:
            backend = pool.submit(WindowsOcrBackend, "en-US").result(timeout=30)
            lines = pool.submit(backend.recognize, img).result(timeout=30)
        checks["winocr_thread"] = any("hello" in ln.text.lower() for ln in lines)
    except Exception:
        checks["winocr"] = False
        checks["winocr_error"] = traceback.format_exc()
        return
    try:
        checks["ocr_ms"] = _measure_ocr()
    except Exception as exc:
        checks["ocr_ms"] = {"error": f"{exc.__class__.__name__}: {exc}"}


def _measure_ocr() -> dict[str, int]:
    """识别耗时（毫秒）：整块区域、一张卡的名字。只是记录，不影响结果。"""
    from PIL import Image, ImageDraw, ImageFont

    from grandmaster.vision.ink import VARIANTS
    from grandmaster.vision.ocr import WindowsOcrBackend

    region = Image.new("RGB", (1613, 648), (1, 15, 16))
    d = ImageDraw.Draw(region)
    small = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 24)
    for x, text in ((250, "Hello Mayhem"), (800, "Second Card"), (1350, "Third Option")):
        d.text((x, 312), text, font=small, fill=(240, 236, 222), anchor="mm")
        d.text((x, 360), "some longer description text here", font=small, fill=(180, 180, 180), anchor="mm")
    images = {"region": region, "one_name": VARIANTS[0].make(region.crop((120, 296, 380, 328)), 1.0).convert("RGB")}
    engine = WindowsOcrBackend("en-US")
    timing = {}
    for name, image in images.items():
        best = 1e9
        for _ in range(3):
            t0 = time.perf_counter()
            engine.recognize(image)
            best = min(best, (time.perf_counter() - t0) * 1000)
        timing[name] = round(best)
    return timing
