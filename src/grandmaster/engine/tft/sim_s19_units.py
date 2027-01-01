"""S19 核心特殊机制弈子的精准 v2 技能定义入口（多段、叠层、变身、强化普攻与无蓝被动）。"""

from __future__ import annotations

from copy import deepcopy
from functools import lru_cache

from grandmaster.engine.tft.sim_s19_units_high import build_s19_units_high
from grandmaster.engine.tft.sim_s19_units_low import build_s19_units_low


def dmg(target: dict, dtype: str, base: list[float], **kw) -> dict:
    is_phys = dtype == "physical"
    out = {
        "kind": "damage",
        "target": target,
        "damage_type": dtype,
        "base": base,
        "ap_ratio": kw.pop("ap_ratio", 0.0 if is_phys else 1.0),
        "ad_ratio": kw.pop("ad_ratio", 1.0 if is_phys else 0.0),
    }
    out.update(kw)
    return out


@lru_cache(maxsize=1)
def _all_s19_units() -> dict[str, dict]:
    merged = build_s19_units_low(dmg)
    merged.update(build_s19_units_high(dmg))
    return merged


def s19_curated_skill_v2(uk: str) -> dict | None:
    """按归一化弈子键返回 S19 精确 v2 技能表；普通单段技能返回 None 走自动 X/Y/Z 文本解析。"""
    spec = _all_s19_units().get(uk)
    return deepcopy(spec) if spec is not None else None
