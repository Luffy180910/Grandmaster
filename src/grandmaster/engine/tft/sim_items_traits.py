"""云顶战斗规则生成（装备、羁绊、强化符文）：解析官网文本词条并挂载 S19 参数化战斗机制。"""

from __future__ import annotations

from grandmaster.data.tft.model import Augment, Catalog, Item, Trait, match_key
from grandmaster.engine.tft.sim_item_table import BASE_ITEM_PANELS, V1_ITEM_HOOKS
from grandmaster.engine.tft.sim_stats import (
    COMPONENT_STATS,
    add_stats,
    norm_item_key,
    parse_text_stats,
    zero_stats,
)
from grandmaster.engine.tft.sim_trait_aug_table import curated_augment_spec, s19_trait_breakpoints

__all__ = [
    "add_stats",
    "compile_augment",
    "compile_augments",
    "compile_item",
    "compile_trait",
    "norm_item_key",
    "parse_text_stats",
    "zero_stats",
]


def compile_item(it: Item) -> dict:
    key = norm_item_key(it.id)
    stats = zero_stats()
    hooks_v2: list[dict] = []

    if it.kind == 1 and key in COMPONENT_STATS:
        add_stats(stats, COMPONENT_STATS[key])
    elif key in BASE_ITEM_PANELS:
        panel, mechs = BASE_ITEM_PANELS[key]
        add_stats(stats, panel)
        hooks_v2 = list(mechs)
    else:
        for comp_id in it.recipe:
            add_stats(stats, COMPONENT_STATS.get(norm_item_key(comp_id), {}))
        add_stats(stats, parse_text_stats(it.text))

    return {
        "id": it.id,
        "name": it.name,
        "stats": stats,
        "hook": V1_ITEM_HOOKS.get(key, "none"),
        "hooks_v2": hooks_v2,
        "grants_trait": it.trait or None,
    }


def compile_trait(tr: Trait, set_no: int | None) -> dict:
    tk = match_key(tr.id, set_no)
    s19 = s19_trait_breakpoints(tk) if set_no == 19 else None
    if s19 is not None:
        return {"id": tr.id, "name": tr.name, "unique": tr.unique, "breakpoints": s19}

    # 通用解析回退（兼容未来赛季或测试编造的羁绊文本）
    bps = []
    team_hint = any(w in tr.text for w in ("你的队伍", "己方队伍", "所有友军"))
    for lv in tr.levels:
        parsed = parse_text_stats(lv.text)
        st = zero_stats(**parsed)
        bps.append({
            "count": int(lv.count),
            "team_stats": st if team_hint else zero_stats(),
            "trait_unit_stats": zero_stats() if team_hint else st,
            "effects": [],
        })
    return {"id": tr.id, "name": tr.name, "unique": tr.unique, "breakpoints": bps}


def compile_augment(aug: Augment, set_no: int | None) -> dict | None:
    ak = match_key(aug.id, set_no)
    spec = curated_augment_spec(ak)
    if spec is not None:
        st, eff = spec
        return {"id": aug.id, "name": aug.name, "team_stats": zero_stats(**st), "effects": eff}
    t = aug.text or ""
    if "你的队伍获得" in t or "己方队伍" in t or "己方弈子" in t:
        parsed = parse_text_stats(t)
        if parsed:
            return {"id": aug.id, "name": aug.name, "team_stats": zero_stats(**parsed), "effects": []}
    return None


def compile_augments(catalog: Catalog) -> list[dict]:
    out = []
    for aug in sorted(catalog.augments.values(), key=lambda x: (x.tier, x.id)):
        compiled = compile_augment(aug, catalog.set_no)
        if compiled is not None:
            out.append(compiled)
    return out
