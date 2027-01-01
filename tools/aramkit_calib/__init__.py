"""ARAMKit 离线校准共享统计与数据读取工具。"""

from __future__ import annotations

import json
import math
import zipfile
from pathlib import Path


def pct(vals: list[float], q: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    pos = (len(s) - 1) * q
    lo = int(math.floor(pos))
    hi = min(len(s) - 1, lo + 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def wpct(pairs: list[tuple[float, float]], q: float) -> float:
    if not pairs:
        return 0.0
    s = sorted(pairs, key=lambda x: x[0])
    tot = sum(w for _, w in s)
    if tot <= 0:
        return 0.0
    target = tot * q
    acc = 0.0
    for val, w in s:
        acc += w
        if acc >= target:
            return val
    return s[-1][0]


def read_raw_all(aramkit_dir: Path) -> tuple[dict[int, dict], dict[int, dict], dict[int, dict], dict[int, dict]]:
    """读取 stats/all 全英雄 JSON 以及 resources 里的英雄/装备/海克斯元数据。"""
    stats_zip = aramkit_dir / "stats.zip"
    res_zip = aramkit_dir / "resources-zh-CN.zip"
    details: dict[int, dict] = {}
    with zipfile.ZipFile(stats_zip) as zf:
        for name in zf.namelist():
            if name.startswith("stats/all/champion-details/") and name.endswith(".json"):
                cid = int(Path(name).stem)
                details[cid] = json.loads(zf.read(name).decode("utf-8-sig"))
    with zipfile.ZipFile(res_zip) as rz:
        prefix = next(n.rsplit("champions.json", 1)[0] for n in rz.namelist() if n.endswith("champions.json"))
        champs = {int(k): v for k, v in json.loads(rz.read(f"{prefix}champions.json").decode("utf-8-sig")).items()}
        items = {
            int(k): v
            for k, v in json.loads(rz.read(f"{prefix}items.json").decode("utf-8-sig")).items()
            if str(k).isdecimal()
        }
        augs = {
            int(k): v
            for k, v in json.loads(rz.read(f"{prefix}augments.json").decode("utf-8-sig")).items()
            if str(k).isdecimal()
        }
    return details, champs, items, augs


def champ_name(champs: dict[int, dict], cid: int) -> str:
    c = champs.get(cid, {})
    return str(c.get("title") or c.get("name") or f"#{cid}")
