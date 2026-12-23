"""下载并缓存云顶统计数据。

直接读 tftstats 网站的公开文件（已征得作者同意），显示时注明来源。每次先看 ``meta.json``，没更新就不再下载，
少占用对方的流量。
"""

from __future__ import annotations

import json
from pathlib import Path

from hexaram.data.tft.model import Catalog
from hexaram.data.tft.stats import StatsFormatError, TftStats, parse_tftstats, patch_key, tftstats_combo

BASE_URL = "https://stats.tftsimulator.app/data/"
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

    def sync(self, catalog: Catalog, have: TftStats | None = None) -> TftStats:
        """联网更新。连不上报 :class:`StatsUnavailable`，读不懂报 :class:`StatsFormatError`，都不会动原来的缓存。

        have：手上已经有的（比如安装包自带的），不给就看缓存。对方没有更新时直接返回它。
        """
        meta_bytes = self._get("meta.json")
        meta = _json(meta_bytes)
        combo, patch = tftstats_combo(meta)
        if patch_key(patch)[:1] != (catalog.set_no,):
            raise StatsUnavailable(f"统计数据是 {patch} 版本，资料是 S{catalog.set_no}，等对方更新")
        have = have or self.load(catalog)
        if have is not None and have.updated == str(meta.get("updated")):
            return have
        stats, units = self._get(f"stats_{combo}.json"), self._get(f"units_{combo}.json")
        result = parse_tftstats(meta, _json(stats), _json(units), catalog)  # 读得懂才写进缓存
        self._write("stats.json", stats)
        self._write("units.json", units)
        self._write("meta.json", meta_bytes)  # 最后写：前面断了的话，下次会重新下载
        return result

    def load(self, catalog: Catalog) -> TftStats | None:
        return load_stats(self.cache_dir, catalog)

    # ------------------------------------------------------------------ 读写
    def _get(self, name: str) -> bytes:
        url = BASE_URL + name
        try:
            resp = self.session.get(url, timeout=self.timeout)
        except Exception as exc:
            raise StatsUnavailable(f"{url} -> {exc.__class__.__name__}: {exc}") from exc
        if resp.status_code != 200:
            raise StatsUnavailable(f"{url} -> HTTP {resp.status_code}")
        return resp.content

    def _write(self, name: str, data: bytes) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.cache_dir / (name + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(self.cache_dir / name)


def load_stats(folder: Path, catalog: Catalog) -> TftStats | None:
    """读缓存或安装包自带的统计，不联网。没有、读不懂或不是这个赛季的都返回 ``None``。"""
    parts = [_read(folder / f"{n}.json") for n in ("meta", "stats", "units")]
    try:
        stats = parse_tftstats(*parts, catalog) if all(parts) else None
    except StatsFormatError:
        return None
    return stats if stats is not None and patch_key(stats.patch)[:1] == (catalog.set_no,) else None


def _read(path: Path) -> dict | None:
    try:
        return _json(path.read_bytes())
    except (OSError, StatsFormatError):
        return None


def _json(data: bytes) -> dict:
    try:
        raw = json.loads(data.decode("utf-8-sig"))
    except ValueError as exc:
        raise StatsFormatError(f"不是有效的 JSON：{exc}") from exc
    if not isinstance(raw, dict):
        raise StatsFormatError("JSON 的最外层不是对象")
    return raw
