"""下载并缓存云顶统计数据。

安装包里带着一份（见 :mod:`~hexaram.data.tft.bundled`），这里负责联网更新：读 tftstats 网站的公开文件
（已征得作者同意），显示时注明来源。每次先看 ``meta.json``，没更新就不再下载，少占用对方的流量。
"""

from __future__ import annotations

import json
from pathlib import Path

from hexaram.data.tft.model import Catalog
from hexaram.data.tft.stats import RANKS, StatsFormatError, TftStats, parse_tftstats, patch_key, tftstats_combo

BASE_URL = "https://stats.tftsimulator.app/data/"
DEFAULT_TIMEOUT = (5.0, 20.0)


class StatsUnavailable(RuntimeError):
    pass


class StatsSource:
    """缓存里是 ``meta.json``，加上每个段位一份 ``stats_<段位>.json`` 和 ``units_<段位>.json``。"""

    def __init__(self, cache_dir: str | Path, session=None, timeout: float | tuple[float, float] = DEFAULT_TIMEOUT) -> None:
        self.cache_dir = Path(cache_dir)
        self.session, self.timeout = session, timeout  # 不给 session 就等第一次联网时再建

    def sync(self, catalog: Catalog) -> dict[str, TftStats]:
        """联网更新，返回 段位 → 统计。连不上报 :class:`StatsUnavailable`，读不懂报 :class:`StatsFormatError`，
        都不会动原来的缓存。"""
        meta_bytes = self._get("meta.json")
        meta = _json(meta_bytes)
        combos = _combos(meta, catalog)
        cached = self.load(catalog)
        if cached.keys() == combos.keys() and self.updated() == str(meta.get("updated")):
            return cached
        files, result = {}, {}
        for rank, combo in combos.items():
            stats, units = self._get(f"stats_{combo}.json"), self._get(f"units_{combo}.json")
            result[rank] = parse_tftstats(meta, _json(stats), _json(units), catalog, rank)  # 都读得懂才写进缓存
            files |= {f"stats_{rank}.json": stats, f"units_{rank}.json": units}
        self.write_files(files | {"meta.json": meta_bytes})
        return result

    def load(self, catalog: Catalog) -> dict[str, TftStats]:
        """读缓存，不联网。没有、读不懂或不是这个赛季的段位不在结果里。"""
        meta, out = self._read("meta.json"), {}
        for rank in RANKS if meta else ():
            stats, units = self._read(f"stats_{rank}.json"), self._read(f"units_{rank}.json")
            if not stats or not units:
                continue
            try:
                parsed = parse_tftstats(meta, stats, units, catalog, rank)
            except StatsFormatError:
                continue
            if patch_key(parsed.patch)[:1] == (catalog.set_no,):
                out[rank] = parsed
        return out

    # ------------------------------------------------------------------ 整份读写，安装包自带的数据也用
    def updated(self) -> str:
        """统计数据的更新时间，例如 ``2026-12-22 14:05 UTC``，可以直接比大小。没有数据或损坏时是空字符串。"""
        whole = all((self.cache_dir / f"{kind}_master.json").exists() for kind in ("stats", "units"))
        meta = self._read("meta.json") if whole else None
        return str(meta.get("updated", "")) if meta else ""

    def read_files(self) -> dict[str, bytes]:
        return {p.name: p.read_bytes() for p in sorted(self.cache_dir.glob("*.json"))}

    def write_files(self, files: dict[str, bytes]) -> None:
        """整份换掉。meta 最后写：前面断了的话，下次会重新下载。"""
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        for name in sorted(files, key=lambda n: n == "meta.json"):
            tmp = self.cache_dir / (name + ".tmp")
            tmp.write_bytes(files[name])
            tmp.replace(self.cache_dir / name)
        for old in self.cache_dir.glob("*.json"):  # 上一份留下的段位不能配上新的 meta
            if old.name not in files:
                old.unlink(missing_ok=True)

    # ------------------------------------------------------------------ 单个文件
    def _get(self, name: str) -> bytes:
        url = BASE_URL + name
        if self.session is None:
            import requests

            self.session = requests.Session()
            self.session.headers["User-Agent"] = "hex-aram-assistant"
        try:
            resp = self.session.get(url, timeout=self.timeout)
        except Exception as exc:
            raise StatsUnavailable(f"{url} -> {exc.__class__.__name__}: {exc}") from exc
        if resp.status_code != 200:
            raise StatsUnavailable(f"{url} -> HTTP {resp.status_code}")
        return resp.content

    def _read(self, name: str) -> dict | None:
        try:
            return _json((self.cache_dir / name).read_bytes())
        except (OSError, StatsFormatError):
            return None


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


def _json(data: bytes) -> dict:
    try:
        raw = json.loads(data.decode("utf-8-sig"))
    except ValueError as exc:
        raise StatsFormatError(f"不是有效的 JSON：{exc}") from exc
    if not isinstance(raw, dict):
        raise StatsFormatError("JSON 的最外层不是对象")
    return raw
