"""安装包自带的云顶数据（打包脚本是 ``packaging/bundle_tft.py``）。

自带的比本地缓存新，就复制进缓存，之后的读取和联网更新都只跟缓存打交道。复制而不是直接读安装目录，
是因为更新程序会换掉整个安装目录，联网更新到的数据不能跟着丢。
"""

from __future__ import annotations

import json
from pathlib import Path

from hexaram.data.bundled import bundled_data_root
from hexaram.data.tft.model import Catalog
from hexaram.data.tft.source import TftSource
from hexaram.data.tft.stats import patch_key
from hexaram.data.tft.stats_source import FILES


def bundled_tft_dir() -> Path | None:
    root = bundled_data_root()
    d = root / "tft" if root is not None else None
    return d if d is not None and (d / "current.txt").exists() else None


def install_bundled(cache_dir: str | Path, bundled: Path | None = None) -> bool:
    """有东西换成自带的就返回 True。写不进去时报 ``OSError``。"""
    bundled = bundled or bundled_tft_dir()
    if bundled is None:
        return False
    source = TftSource(cache_dir)
    changed = False
    raw = TftSource(bundled).read_raw()
    if raw is not None and raw != source.read_raw():
        new, have = TftSource(bundled).load(), source.load()
        if new is not None and (have is None or _age(new) > _age(have)):
            source.write_raw(raw)
            changed = True
    ours, theirs = Path(cache_dir) / "stats", bundled / "stats"
    if _updated(theirs) > _updated(ours):
        parts = [(name, (theirs / name).read_bytes()) for name in FILES]
        ours.mkdir(parents=True, exist_ok=True)
        for name, data in parts:
            tmp = ours / (name + ".tmp")
            tmp.write_bytes(data)
            tmp.replace(ours / name)
        changed = True
    return changed


def _age(c: Catalog) -> tuple:
    return c.set_no or 0, patch_key(c.patch), c.updated


def _updated(stats_dir: Path) -> str:
    """统计数据的更新时间，例如 ``2026-12-22 14:05 UTC``，可以直接比大小。缺文件或损坏时是空字符串。"""
    try:
        if any(not (stats_dir / name).exists() for name in FILES):
            return ""
        return str(json.loads((stats_dir / "meta.json").read_text(encoding="utf-8-sig"))["updated"])
    except (OSError, ValueError, KeyError, TypeError):
        return ""
