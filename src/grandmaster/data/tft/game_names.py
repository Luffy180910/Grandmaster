"""海克斯的另一个叫法。

国服官网资料站的名字有时比游戏慢一步：游戏里已经叫「Drop」，官网过了几天才从「节拍」改过来。读屏看到的是游戏里的，
所以再拿一份 Riot 公开的静态资料（Data Dragon）按编号对照，不一样的记成别名：显示还是用官网的，识别和搜索两个都认。
哪份更准说不准（两份都有过时的时候），所以不互相替换。拿不到时就没有别名。
"""

from __future__ import annotations

import json
from dataclasses import replace

from grandmaster.data.tft.model import Catalog

NAMES_URL = "https://ddragon.leagueoflegends.com/cdn/{patch}.1/data/zh_CN/tft-augments.json"
NAMES_FILE = "names.json"  # 缓存里只存用得上的：官网编号 → Data Dragon 里的名字


def pick_names(text: str, catalog: Catalog) -> str:
    """Data Dragon 的原文 → 要存的内容。读不懂时抛 ValueError。"""
    data = json.loads(text)
    rows = data.get("data") if isinstance(data, dict) else None
    if not isinstance(rows, dict):
        raise ValueError("tft-augments.json 里没有 data")
    out = {}
    for key, row in rows.items():
        name = row.get("name") if isinstance(row, dict) else None
        augment = catalog.augment(str(row.get("id") or key)) if isinstance(name, str) else None
        if augment is not None and name.strip() and not any(c in name for c in "<>@{}"):  # 没填好的占位名字不要
            out.setdefault(augment.id, name.strip())
    return json.dumps(out, ensure_ascii=False, sort_keys=True)


def with_aliases(catalog: Catalog, text: str | None) -> Catalog:
    try:
        names = json.loads(text) if text else None
    except ValueError:
        names = None
    if not isinstance(names, dict):
        return catalog
    augments = {i: replace(a, aka=names[i]) if isinstance(names.get(i), str) and names[i] != a.name else a
                for i, a in catalog.augments.items()}
    return replace(catalog, augments=augments, _index={})
