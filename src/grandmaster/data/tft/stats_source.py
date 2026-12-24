"""下载并缓存云顶统计数据。

直接读 tftstats 网站的公开文件（已征得作者同意），显示时注明来源。每次先看 ``meta.json``，没更新就不再下载，
少占用对方的流量。

缓存和安装包里都是 ``meta.json``，加上每个段位一份 ``stats_<段位>.json`` 和 ``units_<段位>.json``。
"""

from __future__ import annotations

import json
from pathlib import Path

from grandmaster.data.tft.model import Catalog
from grandmaster.data.tft.stats import RANKS, StatsFormatError, TftStats, parse_tftstats, patch_key, tftstats_combo
from grandmaster.version import USER_AGENT

BASE_URL = "https://stats.tftsimulator.app/data/"
DEFAULT_TIMEOUT = (5.0, 20.0)
ByRank = dict[str, TftStats]  # 段位 → 统计，从低到高


class StatsUnavailable(RuntimeError):
    """连不上，或者对方还没有这个赛季的数据。"""


class StatsSource:
    def __init__(self, cache_dir: str | Path, session=None, timeout: float | tuple[float, float] = DEFAULT_TIMEOUT) -> None:
        self.cache_dir = Path(cache_dir)
        if session is None:
            import requests

            session = requests.Session()
            session.headers["User-Agent"] = USER_AGENT
        self.session, self.timeout = session, timeout

    def sync(self, catalog: Catalog, have: ByRank | None = None) -> ByRank:
        """联网更新。连不上报 :class:`StatsUnavailable`，读不懂报 :class:`StatsFormatError`，都不会动原来的缓存。

        have：手上已经有的（比如安装包自带的），不给就看缓存。对方没有更新时直接返回它。
        """
        meta_bytes = self._get("meta.json")
        meta = _json(meta_bytes)
        combos = _combos(meta, catalog)
        have = have or self.load(catalog)
        if have.keys() == combos.keys() and updated(have) == str(meta.get("updated")):
            return have
        files, result = {}, {}
        for rank, combo in combos.items():
            stats, units = self._get(f"stats_{combo}.json"), self._get(f"units_{combo}.json")
            result[rank] = parse_tftstats(meta, _json(stats), _json(units), catalog, rank)  # 都读得懂才写进缓存
            files |= {f"stats_{rank}.json": stats, f"units_{rank}.json": units}
        self._replace(files | {"meta.json": meta_bytes})
        return result

    def load(self, catalog: Catalog) -> ByRank:
        return load_stats(self.cache_dir, catalog)

    # ------------------------------------------------------------------ 读写
    def _get(self, name: str) -> bytes:
        url = BASE_URL + name
        try:
            resp = self.session.get(url, timeout=self.timeout)
        except Exception as exc:
            raise StatsUnavailable(f"{url} -> {exc.__class__.__name__}") from exc
        if resp.status_code != 200:
            raise StatsUnavailable(f"{url} -> HTTP {resp.status_code}")
        return resp.content

    def _replace(self, files: dict[str, bytes]) -> None:
        """整份换掉。meta 最后写：前面断了的话，下次会重新下载。"""
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        for name, data in files.items():
            tmp = self.cache_dir / (name + ".tmp")
            tmp.write_bytes(data)
            tmp.replace(self.cache_dir / name)
        for old in self.cache_dir.glob("*.json"):  # 上一份留下的段位不能配上新的 meta
            if old.name not in files:
                old.unlink(missing_ok=True)


def load_stats(folder: Path, catalog: Catalog) -> ByRank:
    """读缓存或安装包自带的统计，不联网。没有、读不懂或不是这个赛季的段位不在结果里。"""
    meta, out = _read(folder / "meta.json"), {}
    for rank in RANKS if meta else ():
        stats, units = _read(folder / f"stats_{rank}.json"), _read(folder / f"units_{rank}.json")
        try:
            parsed = parse_tftstats(meta, stats, units, catalog, rank) if stats and units else None
        except StatsFormatError:
            continue
        if parsed is not None and patch_key(parsed.patch)[:1] == (catalog.set_no,):
            out[rank] = parsed
    return out


def updated(stats: ByRank) -> str:
    """这份统计的更新时间，例如 ``2026-12-22 14:05 UTC``，可以直接比大小。几个段位是同一份里的，时间一样。"""
    return next((s.updated for s in stats.values()), "")


def _combos(meta: dict, catalog: Catalog) -> dict[str, str]:
    """段位 → 要下载的编号。大师以上必须有；更高的段位在新赛季刚开始时可能还没有足够的对局。"""
    out = {}
    for rank in RANKS:
        try:
            combo, patch = tftstats_combo(meta, rank)
        except StatsFormatError:
            if rank == "master":
                raise
            continue
        if patch_key(patch)[:1] == (catalog.set_no,):
            out[rank] = combo
        elif rank == "master":
            raise StatsUnavailable(f"统计数据是 {patch} 版本，资料是 S{catalog.set_no}，等对方更新")
    return out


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
