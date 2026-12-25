"""本地已有的云顶资料和统计，不联网。"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

from grandmaster.data.tft.model import Catalog
from grandmaster.data.tft.source import load_catalog
from grandmaster.data.tft.stats import patch_key
from grandmaster.data.tft.stats_source import ByRank, load_stats, updated


def load_local(folders: Iterable[Path | None]) -> tuple[Catalog | None, ByRank]:
    """安装包自带的和自己联网更新过的，哪份新用哪份。统计要和资料是同一个赛季的。"""
    found = [Path(f) for f in folders if f is not None]
    catalogs = [c for f in found if (c := load_catalog(f)) is not None]
    if not catalogs:
        return None, {}
    catalog = max(catalogs, key=lambda c: (c.set_no or 0, patch_key(c.patch), c.updated))
    return catalog, max((load_stats(f / "stats", catalog) for f in found), key=updated)
