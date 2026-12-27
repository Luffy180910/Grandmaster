"""开一个主窗口，换页、截图。不连客户端、不联网，也不碰本机真的设置和记录。"""

from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QAbstractAnimation
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication, QWidget

from grandmaster.config import Settings
from grandmaster.geometry import Rect
from grandmaster.services.controller import Controller
from grandmaster.system.windows import WindowInfo
from grandmaster.ui import window as mw
from grandmaster.ui.icons import IconCache
from grandmaster.ui.ingame.layer import InGameLayer
from grandmaster.ui.pages.base import Page
from grandmaster.ui.theme import Theme
from ui_shots.cramped import cramped

BEHIND = QColor("#35506B")  # 面板后面垫的颜色


def data_dir_of(path: Path) -> Path:
    latest = path / "latest.json"
    return path / json.loads(latest.read_text(encoding="utf-8-sig"))["path"] if latest.exists() else path


def prepare(home: Path, icons: Path | None, tft: Path | None) -> None:
    """程序的数据都指到 home 里。要在开第一个窗口之前叫。"""
    for name in ("LOCALAPPDATA", "APPDATA", "XDG_DATA_HOME", "XDG_CONFIG_HOME"):  # Windows 和别的系统各看各的
        os.environ[name] = str(home)
    IconCache._request = lambda self, url: None  # 没有的图标不去下载
    mw.bundled_icons_dir = lambda: icons
    if tft:
        shutil.copytree(tft, home / "data" / "tft")


class Stage:
    """一种外观的主窗口，和叠在游戏上的那一层。"""

    def __init__(self, app: QApplication, home: Path, args, look: str) -> None:
        self.app, self.home, self.args, self.look = app, home, args, look
        self.problems: list[str] = []
        self.settings = Settings(data_dir=str(home / "data"), auto_update_data=False, auto_update_app=False, ocr_backend="none",
                                 appearance=look)
        self.settings.save = lambda *a, **k: None
        self.theme = Theme.create(self.settings.accent, look)
        self.theme.apply(app)
        self.c = Controller(self.settings)
        self.window = mw.MainWindow(self.c, self.theme)
        self.ingame = InGameLayer(self.c, self.theme, self.window.icons, lambda _name: WindowInfo(Rect(0, 0, 1600, 900), True))
        self.window.attach(self.ingame)
        self.c.data.load(data_dir_of(args.data))
        self.wait(lambda: self.c.data.band_gaps is not None)
        self.window.resize(args.width, args.height)
        self.window.show()

    # ------------------------------------------------------------------ 等
    def settle(self, sec: float = 0.01) -> None:
        """等版面排好。正在淡入淡出的直接到最后的样子，不然每次截到的深浅不一样。"""
        end = time.time() + sec
        while time.time() < end:
            self.app.processEvents()
        for motion in self.window.findChildren(QAbstractAnimation):
            if motion.state() == QAbstractAnimation.Running:
                motion.setCurrentTime(motion.totalDuration())
        for _ in range(3):  # 换过内容后要排几轮才排得好，机器慢时也要等它排完再截图
            self.app.processEvents()

    def wait(self, ready: Callable[[], bool], sec: float = 15) -> None:
        end = time.time() + sec
        while not ready() and time.time() < end:
            self.settle(0.02)

    # ------------------------------------------------------------------ 截图
    def shot(self, name: str, page: Page) -> None:
        """翻到这一页截一张。放不下的字只查一次，深浅两种外观是一样的。"""
        self.window.show_page(page)
        self.settle()
        self.save(self.window.grab(), f"{self.look}-{name}")
        if self.look == "dark":
            self.check(self.window, name)
        if self.args.full:
            self.save(page.grab(), f"{self.look}-{name}-full")

    def shot_panel(self, name: str, panel: QWidget) -> None:
        """叠在画面上的一块面板，后面垫一层颜色。"""
        panel.resize(panel.fitted())
        panel.show()
        self.settle()
        self.check(panel, name)
        img = QImage(panel.width() + 40, panel.height() + 40, QImage.Format_RGB32)
        img.fill(BEHIND)
        p = QPainter(img)
        p.drawPixmap(20, 20, panel.grab())
        p.end()
        self.save(img, name)

    def check(self, root: QWidget, name: str) -> None:
        self.problems += [f"{name}：{line}" for line in cramped(root, self.theme)]

    def save(self, picture, name: str) -> None:
        picture.save(str(self.args.out / f"{name}.png"), "PNG", 88)

    def close(self) -> None:
        self.ingame.close()
        self.c.shutdown()
        self.window.close()
        self.window.deleteLater()
        self.settle()
