"""装备、英雄、海克斯图标的异步下载与磁盘缓存。

- 装备图标地址来自数据里的 item_metadata；
- 英雄头像和海克斯图标来自 CommunityDragon（官方客户端资源），打包时已经下载进安装包，
  平时不联网；遇到安装包里没有的新英雄、新海克斯才临时去下。

下载失败时界面退回文字，不影响使用。
"""

from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from hexaram.data.icon_urls import AUGMENT_MAP, champion_icon_url, icon_file_name

__all__ = ["IconCache", "champion_icon_url"]


class IconCache(QObject):
    loaded = Signal(str)  # url

    def __init__(self, cache_dir: Path, parent: QObject | None = None, bundled_dir: Path | None = None) -> None:
        super().__init__(parent)
        self.cache_dir = Path(cache_dir)
        self.bundled_dir = Path(bundled_dir) if bundled_dir else None  # 安装包自带的图标
        self._mem: dict[str, QPixmap] = {}
        self._scaled: dict[tuple[str, int], QPixmap] = {}
        self._pending: set[str] = set()
        self._failed: set[str] = set()
        self._nam: QNetworkAccessManager | None = None
        self._augments: dict[int, str] | None = None

    def _file(self, url: str) -> Path:
        return self.cache_dir / icon_file_name(url)

    # ------------------------------------------------------------------ 地址
    def augment_url(self, augment_id: int) -> str:
        """海克斯图标地址；安装包里没有对照表（源码运行）时返回空字符串。"""
        if self._augments is None:
            self._augments = {}
            path = self.bundled_dir / AUGMENT_MAP if self.bundled_dir else None
            if path is not None and path.exists():
                try:
                    raw = json.loads(path.read_text(encoding="utf-8"))
                    self._augments = {int(k): str(v) for k, v in raw.items()}
                except (OSError, ValueError):
                    pass
        return self._augments.get(int(augment_id), "")

    # ------------------------------------------------------------------ 取图
    def scaled(self, url: str, px: int) -> QPixmap | None:
        """缩小到 px 像素的图标（高质量缩放并缓存，蜂窝墙一次要画一百多个）。"""
        key = (url, int(px))
        pm = self._scaled.get(key)
        if pm is None:
            full = self.get(url)
            if full is None:
                return None
            pm = full if min(full.width(), full.height()) <= px else full.scaled(
                px, px, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            self._scaled[key] = pm
        return pm

    def get(self, url: str) -> QPixmap | None:
        if not url or url in self._failed:
            return None
        pm = self._mem.get(url)
        if pm is not None:
            return pm
        name = self._file(url).name
        for folder in (self.bundled_dir, self.cache_dir):
            if folder is None:
                continue
            path = folder / name
            if path.exists():
                pm = QPixmap()
                try:
                    ok = pm.loadFromData(path.read_bytes())  # 按内容识别格式：打包的头像其实是 JPEG
                except OSError:
                    ok = False
                if ok:
                    self._mem[url] = pm
                    return pm
        self._request(url)
        return None

    def _request(self, url: str) -> None:
        if url in self._pending or not url.startswith(("http://", "https://")):
            return
        if self._nam is None:
            self._nam = QNetworkAccessManager(self)
            self._nam.finished.connect(self._on_finished)
        self._pending.add(url)
        req = QNetworkRequest(QUrl(url))
        req.setTransferTimeout(8000)
        self._nam.get(req)

    def _on_finished(self, reply: QNetworkReply) -> None:
        url = reply.request().url().toString()
        self._pending.discard(url)
        data = bytes(reply.readAll())
        ok = reply.error() == QNetworkReply.NoError
        reply.deleteLater()
        pm = QPixmap()
        if not ok or not pm.loadFromData(data):
            self._failed.add(url)
            return
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            pm.save(str(self._file(url)), "PNG")
        except OSError:
            pass
        self._mem[url] = pm
        self.loaded.emit(url)
