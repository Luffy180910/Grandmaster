"""装备图标的异步下载与磁盘缓存（图标地址来自数据里的 item_metadata）。

下载失败时界面退回文字，不影响使用。
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest


class IconCache(QObject):
    loaded = Signal(str)  # url

    def __init__(self, cache_dir: Path, parent: QObject | None = None, bundled_dir: Path | None = None) -> None:
        super().__init__(parent)
        self.cache_dir = Path(cache_dir)
        self.bundled_dir = Path(bundled_dir) if bundled_dir else None  # 安装包自带的图标
        self._mem: dict[str, QPixmap] = {}
        self._pending: set[str] = set()
        self._failed: set[str] = set()
        self._nam: QNetworkAccessManager | None = None

    def _file(self, url: str) -> Path:
        return self.cache_dir / (hashlib.sha1(url.encode("utf-8")).hexdigest() + ".png")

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
                pm = QPixmap(str(path))
                if not pm.isNull():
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
