"""下载并缓存云顶资料。

来源是国服官网资料站（lol.qq.com/tft）自己在用的公开静态文件，不用登录，国内直连很快：

``chess.js`` 弈子、``race.js`` / ``job.js`` 羁绊、``equip.js`` 装备、``hex.js`` 强化符文。

只读这几个文件，不碰官网统计用的接口（那是没有公开的内部接口，见 AGENTS.md 第 3 节）。

缓存按「赛季-版本」分目录，原文照存，读取时再解析：以后解析规则改了，旧缓存不用重新下载。
新下载的先整份解析一遍，读得懂才替换旧的；读不懂就继续用旧的。
"""

from __future__ import annotations

import re
import shutil
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from hexaram.data.tft.model import Catalog
from hexaram.data.tft.tencent import CATALOG_FILES, FormatError, parse_catalog, parse_file

CATALOG_URL = "https://game.gtimg.cn/images/lol/act/img/tft/js/{name}.js"
DEFAULT_TIMEOUT = (5.0, 20.0)  # (连接, 读取)
ATTRIBUTION = "云顶资料来自国服官网资料站 lol.qq.com/tft，内容归腾讯和 Riot Games"


class HttpSession(Protocol):
    def get(self, url: str, timeout: float = ...): ...


class TftDataError(RuntimeError):
    pass


@dataclass(frozen=True)
class TftSync:
    catalog: Catalog
    directory: Path
    changed: bool  # 和手上的缓存相比有没有变化


class TftSource:
    def __init__(
        self,
        cache_dir: str | Path,
        session: HttpSession | None = None,
        timeout: float | tuple[float, float] = DEFAULT_TIMEOUT,
    ) -> None:
        self.cache_dir = Path(cache_dir)
        if session is None:
            import requests

            session = requests.Session()
            session.headers["User-Agent"] = "hex-aram-assistant"
        self.session = session
        self.timeout = timeout

    # ------------------------------------------------------------------ 网络
    def _get(self, url: str) -> str:
        try:
            resp = self.session.get(url, timeout=self.timeout)
        except Exception as exc:
            raise TftDataError(f"{url} -> {exc.__class__.__name__}: {exc}") from exc
        status = getattr(resp, "status_code", 200)
        if status != 200:
            raise TftDataError(f"{url} -> HTTP {status}")
        return resp.content.decode("utf-8-sig", errors="replace")

    def sync(self) -> TftSync:
        """下载最新资料。失败时抛 :class:`TftDataError`，已有的缓存不受影响。"""
        with ThreadPoolExecutor(max_workers=len(CATALOG_FILES), thread_name_prefix="hexaram-tft") as pool:
            texts = dict(zip(CATALOG_FILES, pool.map(lambda n: self._get(CATALOG_URL.format(name=n)), CATALOG_FILES)))
        try:
            header, _ = parse_file(texts["chess"], "chess")
        except FormatError as exc:
            raise TftDataError(str(exc)) from exc
        target = self.cache_dir / f"{header.season}-{header.version}"
        try:
            catalog = parse_catalog(texts)
        except FormatError as exc:
            raise TftDataError(str(exc)) from exc

        changed = any(_read(target / f"{name}.js") != text for name, text in texts.items())
        self.write_raw((target.name, texts))
        return TftSync(catalog, target, changed)

    # ------------------------------------------------------------------ 本地
    def load(self) -> Catalog | None:
        """读取缓存的资料，不联网。没有或损坏时返回 ``None``。"""
        raw = self.read_raw()
        try:
            return parse_catalog(raw[1]) if raw else None
        except FormatError:
            return None

    def read_raw(self) -> tuple[str, dict[str, str]] | None:
        """当前这份资料的目录名和原文，缺文件时返回 ``None``。"""
        name = (_read(self.cache_dir / "current.txt") or "").strip()
        if not re.fullmatch(r"[\w.]+-[\d.]+", name):
            return None
        texts = {n: t for n in CATALOG_FILES if (t := _read(self.cache_dir / name / f"{n}.js")) is not None}
        return (name, texts) if len(texts) == len(CATALOG_FILES) else None

    def write_raw(self, raw: tuple[str, dict[str, str]]) -> None:
        name, texts = raw
        target = self.cache_dir / name
        files = {f"{n}.js": text for n, text in texts.items()}
        if any(_read(target / n) != text for n, text in files.items()):
            self._store(target, files)
        self._set_current(target)

    def _store(self, target: Path, files: dict[str, str]) -> None:
        tmp = target.with_name(target.name + ".partial")
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        for name, text in files.items():
            (tmp / name).write_text(text, encoding="utf-8", newline="")
        if target.exists():
            shutil.rmtree(target)
        tmp.rename(target)

    def _set_current(self, target: Path) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        (self.cache_dir / "current.txt").write_text(target.name, encoding="utf-8")


def _read(path: Path) -> str | None:
    try:
        with path.open(encoding="utf-8", newline="") as f:  # 不转换换行，才能和下载的原文逐字比较
            return f.read()
    except (OSError, UnicodeDecodeError):
        return None
