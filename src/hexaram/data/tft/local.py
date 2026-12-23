"""本地已有的云顶资料和统计，不联网。"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

from hexaram.data.tft.model import Catalog
from hexaram.data.tft.source import load_catalog
from hexaram.data.tft.stats import TftStats, patch_key
from hexaram.data.tft.stats_source import load_stats


def load_local(folders: Iterable[Path | None]) -> tuple[Catalog | None, TftStats | None]:
    """安装包自带的和自己联网更新过的，哪份新用哪份。统计要和资料是同一个赛季的。"""
    found = [Path(f) for f in folders if f is not None]
    catalogs = [c for f in found if (c := load_catalog(f)) is not None]
    if not catalogs:
        return None, None
    catalog = max(catalogs, key=lambda c: (c.set_no or 0, patch_key(c.patch), c.updated))
    stats = [s for f in found if (s := load_stats(f / "stats", catalog)) is not None]
    return catalog, max(stats, key=lambda s: s.updated, default=None)
