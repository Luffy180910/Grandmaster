"""下载并缓存云顶统计数据，决定用哪个来源。

- 自己采集的放在本仓库的 ``tft-stats`` 分支，经过和大乱斗数据一样的几个镜像下载；
- tftstats 直接读它自己网站的公开文件。它**没有写使用许可**，所以只在使用者自己的电脑上读取和缓存，
  不提交到仓库、不放进安装包、不经过镜像转存，显示时注明来源。每次先看 ``meta.json``，没更新就不再下载。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from hexaram.data.tft.model import Catalog
from hexaram.data.tft.stats import (
    RIOT,
    TFTSTATS,
    StatsFormatError,
    TftStats,
    parse_riot,
    parse_tftstats,
    patch_key,
    tftstats_combo,
)

OWN_REPO = "Luffy180910/hex-aram-assistant"
OWN_MIRRORS = (
    f"https://raw.githubusercontent.com/{OWN_REPO}/tft-stats/latest.json",
    f"https://cdn.jsdelivr.net/gh/{OWN_REPO}@tft-stats/latest.json",
    f"https://fastly.jsdelivr.net/gh/{OWN_REPO}@tft-stats/latest.json",
)
TFTSTATS_BASE = "https://stats.tftsimulator.app/data/"
MIN_OWN_GAMES = 3000  # 自己采集的少于这么多局时，优先用 tftstats
DEFAULT_TIMEOUT = (5.0, 20.0)


class StatsUnavailable(RuntimeError):
    pass


class StatsSource:
    def __init__(self, cache_dir: str | Path, session=None, timeout: float | tuple[float, float] = DEFAULT_TIMEOUT) -> None:
        self.cache_dir = Path(cache_dir)
        if session is None:
            import requests

            session = requests.Session()
            session.headers["User-Agent"] = "hex-aram-assistant"
        self.session, self.timeout = session, timeout

    # ------------------------------------------------------------------ 网络
    def _get(self, url: str) -> bytes:
        try:
            resp = self.session.get(url, timeout=self.timeout)
        except Exception as exc:
            raise StatsUnavailable(f"{url} -> {exc.__class__.__name__}: {exc}") from exc
        if resp.status_code != 200:
            raise StatsUnavailable(f"{url} -> HTTP {resp.status_code}")
        return resp.content

    def sync_riot(self, catalog: Catalog) -> TftStats:
        errors = []
        for url in OWN_MIRRORS:
            try:
                data = self._get(url)
                stats = parse_riot(_json(data), catalog)
            except (StatsUnavailable, StatsFormatError) as exc:
                errors.append(str(exc))
                continue
            self._write("riot.json", data)
            return stats
        raise StatsUnavailable("\n".join(errors))

    def sync_tftstats(self, catalog: Catalog) -> TftStats:
        meta_bytes = self._get(TFTSTATS_BASE + "meta.json")
        meta = _json(meta_bytes)
        combo, _ = tftstats_combo(meta)
        have = self._read("tftstats-meta.json")
        cached = self.load(TFTSTATS, catalog)
        if cached is not None and have is not None and have.get("updated") == meta.get("updated"):
            return cached
        stats = self._get(f"{TFTSTATS_BASE}stats_{combo}.json")
        units = self._get(f"{TFTSTATS_BASE}units_{combo}.json")
        result = parse_tftstats(meta, _json(stats), _json(units), catalog)  # 读得懂才写进缓存
        self._write("tftstats-stats.json", stats)
        self._write("tftstats-units.json", units)
        self._write("tftstats-meta.json", meta_bytes)  # 最后写：前面断了的话，下次会重新下载
        return result

    def sync(self, catalog: Catalog, only: str | None = None) -> tuple[dict[str, TftStats], dict[str, str]]:
        """两个来源都更新一遍，返回 (能用的, 失败原因)。连不上时用缓存里的。"""
        jobs: dict[str, Callable[[Catalog], TftStats]] = {RIOT: self.sync_riot, TFTSTATS: self.sync_tftstats}
        got, errors = {}, {}
        for name, job in jobs.items():
            if only not in (None, name):
                continue
            try:
                got[name] = job(catalog)
            except (StatsUnavailable, StatsFormatError, OSError) as exc:
                errors[name] = str(exc)
                cached = self.load(name, catalog)
                if cached is not None:
                    got[name] = cached
        return got, errors

    # ------------------------------------------------------------------ 本地
    def load(self, source: str, catalog: Catalog) -> TftStats | None:
        """读缓存，不联网。没有、读不懂或不是这个赛季的都返回 ``None``。"""
        try:
            if source == RIOT:
                raw = self._read("riot.json")
                stats = parse_riot(raw, catalog) if raw else None
            else:
                parts = [self._read(f"tftstats-{n}.json") for n in ("meta", "stats", "units")]
                stats = parse_tftstats(*parts, catalog) if all(parts) else None
        except StatsFormatError:
            return None
        return stats if stats is not None and _same_set(stats, catalog) else None

    def load_all(self, catalog: Catalog) -> dict[str, TftStats]:
        return {n: s for n in (RIOT, TFTSTATS) if (s := self.load(n, catalog)) is not None}

    def _write(self, name: str, data: bytes) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.cache_dir / (name + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(self.cache_dir / name)

    def _read(self, name: str) -> dict | None:
        try:
            return _json((self.cache_dir / name).read_bytes())
        except (OSError, StatsFormatError):
            return None


def choose(available: dict[str, TftStats], catalog: Catalog, prefer: str = "auto") -> TftStats | None:
    """用哪一份。自己采集的对局够多、版本不落后时优先，否则用 tftstats；``prefer`` 可以指定来源。"""
    usable = {k: s for k, s in available.items() if _same_set(s, catalog)}
    if prefer in usable:
        return usable[prefer]
    own, other = usable.get(RIOT), usable.get(TFTSTATS)
    if own is None or other is None:
        return own or other
    behind = patch_key(own.patch) < patch_key(other.patch)
    return other if own.games < MIN_OWN_GAMES or behind else own


def _same_set(stats: TftStats, catalog: Catalog) -> bool:
    return patch_key(stats.patch)[:1] == (catalog.set_no,)


def _json(data: bytes) -> dict:
    try:
        raw = json.loads(data.decode("utf-8-sig"))
    except ValueError as exc:
        raise StatsFormatError(f"不是有效的 JSON：{exc}") from exc
    if not isinstance(raw, dict):
        raise StatsFormatError("JSON 的最外层不是对象")
    return raw
