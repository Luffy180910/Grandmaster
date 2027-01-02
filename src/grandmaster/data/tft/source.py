"""下载并缓存云顶资料。

来源是国服官网资料站（lol.qq.com/tft）自己在用的公开静态文件，不用登录，国内直连很快：

``chess.js`` 弈子、``race.js`` / ``job.js`` 羁绊、``equip.js`` 装备、``hex.js`` 强化符文。

海克斯的别名来自 Riot 的公开静态资料（:mod:`~grandmaster.data.tft.game_names`），拿不到也不影响别的。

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

from grandmaster.data.tft.cdragon import CDRAGON_FILE, load_cdragon, with_cdragon
from grandmaster.data.tft.game_names import NAMES_FILE, NAMES_URL, pick_names, with_aliases
from grandmaster.data.tft.model import Catalog
from grandmaster.data.tft.tencent import CATALOG_FILES, FormatError, parse_catalog, parse_file
from grandmaster.version import USER_AGENT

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
            session.headers["User-Agent"] = USER_AGENT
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
        with ThreadPoolExecutor(max_workers=len(CATALOG_FILES), thread_name_prefix="grandmaster-tft") as pool:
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

        files = {f"{name}.js": text for name, text in texts.items()}
        names = self._names(catalog) or _read(target / NAMES_FILE)
        if names:
            files[NAMES_FILE] = names
            catalog = with_aliases(catalog, names)
        changed = any(_read(target / name) != text for name, text in files.items())
        if changed:
            self._store(target, files)
        self._set_current(target)
        return TftSync(catalog, target, changed)

    def _names(self, catalog: Catalog) -> str | None:
        """海克斯的别名。只是锦上添花，拿不到就算了。"""
        try:
            return pick_names(self._get(NAMES_URL.format(patch=catalog.patch)), catalog)
        except (TftDataError, ValueError):
            return None

    # ------------------------------------------------------------------ 本地
    def load(self) -> Catalog | None:
        return load_catalog(self.cache_dir)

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


def load_catalog(folder: Path) -> Catalog | None:
    """读取缓存或安装包自带的资料，不联网。没有或损坏时返回 ``None``。"""
    name = (_read(folder / "current.txt") or "").strip()
    if not re.fullmatch(r"[\w.]+-[\d.]+", name):
        return None
    texts = {n: _read(folder / name / f"{n}.js") for n in CATALOG_FILES}
    if any(t is None for t in texts.values()):
        return None
    try:
        cat = with_aliases(parse_catalog(texts), _read(folder / name / NAMES_FILE))  # type: ignore[arg-type]
    except FormatError:
        return None
    cd = load_cdragon(folder / name / CDRAGON_FILE, cat.set_no) or load_cdragon(folder / CDRAGON_FILE, cat.set_no)
    return with_cdragon(cat, cd)


def _read(path: Path) -> str | None:
    try:
        with path.open(encoding="utf-8", newline="") as f:  # 不转换换行，才能和下载的原文逐字比较
            return f.read()
    except (OSError, UnicodeDecodeError):
        return None
