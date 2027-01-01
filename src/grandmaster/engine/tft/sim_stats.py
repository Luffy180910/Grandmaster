"""云顶战斗属性基础表与文本词条解析工具：供装备、羁绊与强化符文规则复用。"""

from __future__ import annotations

import re

COMPONENT_STATS: dict[str, dict[str, float]] = {
    "bfsword": {"ad_pct": 0.10},
    "chainvest": {"armor": 20.0},
    "giantsbelt": {"max_hp": 150.0},
    "needlesslylargerod": {"ap": 10.0},
    "negatroncloak": {"mr": 20.0},
    "recurvebow": {"attack_speed_pct": 0.10},
    "sparringgloves": {"crit_chance": 0.20},
    "tearofthegoddess": {"mana_regen": 1.0, "mana_start": 15.0},
}

_STAT_PATTERNS: tuple[tuple[str, str, float], ...] = (
    (r"(?:获得|\+)\s*(\d+(?:\.\d+)?)%\s*(?:额外)?最大生命值", "hp_pct", 0.01),
    (r"(?:获得|\+)\s*(\d+(?:\.\d+)?)\s*(?:最大)?生命值(?!%)", "max_hp", 1.0),
    (r"(?:获得|\+)\s*(\d+(?:\.\d+)?)%\s*(?:额外)?(?:物理加成|攻击力)", "ad_pct", 0.01),
    (r"(?:获得|\+)\s*(\d+(?:\.\d+)?)%?\s*(?:额外)?(?:法术加成|法术强度)", "ap", 1.0),
    (r"(?:获得|\+)\s*(\d+(?:\.\d+)?)\s*护甲(?:和|与)?(?:魔抗|魔法抗性)?", "armor", 1.0),
    (r"(?:获得|\+)\s*(\d+(?:\.\d+)?)\s*(?:护甲(?:和|与)?)?(?:魔抗|魔法抗性)", "mr", 1.0),
    (r"(\d+(?:\.\d+)?)\s*护甲魔抗", "armor", 1.0),
    (r"(\d+(?:\.\d+)?)\s*护甲魔抗", "mr", 1.0),
    (r"(?:获得|\+)\s*(\d+(?:\.\d+)?)%\s*(?:额外)?攻击速度", "attack_speed_pct", 0.01),
    (r"(?:获得|\+)\s*(\d+(?:\.\d+)?)%\s*暴击(?:几率|率)", "crit_chance", 0.01),
    (r"(?:获得|\+)\s*(\d+(?:\.\d+)?)%\s*(?:额外)?暴击伤害", "crit_damage", 0.01),
    (r"战斗开始时[：:]?\s*获得\s*(\d+(?:\.\d+)?)\s*法力值", "mana_start", 1.0),
    (r"(?:获得|\+)\s*(\d+(?:\.\d+)?)\s*法力回复", "mana_regen", 1.0),
    (r"从所有来源中获得(?:额外的)?\s*(\d+(?:\.\d+)?)%\s*(?:额外)?法力值", "mana_gain_mul", 0.01),
    (r"(?:获得|\+)\s*(\d+(?:\.\d+)?)%\s*(?:额外)?全能吸血", "omnivamp", 0.01),
    (r"(?:获得|\+)\s*(\d+(?:\.\d+)?)%\s*(?:额外)?伤害增幅", "damage_amp", 0.01),
    (r"(?:获得|受到的.*伤害减少)\s*(\d+(?:\.\d+)?)%\s*(?:伤害减免)?", "durability", 0.01),
    (r"治疗量和护盾值提升\s*(\d+(?:\.\d+)?)%", "heal_shield_pct", 0.01),
    (r"获得\s*\+(\d+)\s*攻击距离", "range_bonus", 1.0),
)

_DYNAMIC_SPLIT = (
    r"每过?\s*\d+(?:\.\d+)?\s*秒|每次(?:普攻|攻击|施放|参与击杀)"
    r"|在\s*\d+%\s*生命值|在战斗开始\s*\d+\s*秒|在\s*\d+\s*秒后"
)


def zero_stats(**overrides) -> dict[str, object]:
    base: dict[str, object] = {
        "max_hp": 0.0,
        "hp_pct": 0.0,
        "ad": 0.0,
        "ad_pct": 0.0,
        "ap": 0.0,
        "armor": 0.0,
        "mr": 0.0,
        "attack_speed_pct": 0.0,
        "crit_chance": 0.0,
        "crit_damage": 0.0,
        "mana_start": 0.0,
        "mana_per_attack": 0.0,
        "damage_amp": 0.0,
        "durability": 0.0,
        "omnivamp": 0.0,
        "mana_regen": 0.0,
        "mana_gain_mul": 0.0,
        "heal_shield_pct": 0.0,
        "spell_crit": False,
        "cc_immune_s": 0.0,
        "range_bonus": 0,
        "flat_damage_reduction": 0.0,
        "bonus_true_damage_pct": 0.0,
    }
    base.update(overrides)
    return base


def add_stats(dst: dict[str, object], src: dict[str, object]) -> None:
    for k, v in src.items():
        if isinstance(v, bool):
            dst[k] = bool(dst.get(k, False) or v)
        elif k == "range_bonus":
            dst[k] = int(dst.get(k, 0)) + int(v)
        elif k in dst:
            dst[k] = round(float(dst[k]) + float(v), 4)


def norm_item_key(item_id: str) -> str:
    s = re.sub(r"[^0-9a-z]", "", item_id.lower())
    for prefix in ("dacomponent", "daitemartifact", "daartifact", "tftitem", "da"):
        if s.startswith(prefix):
            s = s[len(prefix):]
    return s


def parse_text_stats(text: str) -> dict[str, object]:
    out: dict[str, object] = {}
    if not text:
        return out
    # 避免把周期叠加或低血量条件后的数字误算进开局常驻属性
    head = re.split(_DYNAMIC_SPLIT, text)[0]
    for pat, key, scale in _STAT_PATTERNS:
        if m := re.search(pat, head):
            val = float(m.group(1)) * scale
            out[key] = int(round(val)) if key == "range_bonus" else round(float(out.get(key, 0.0)) + val, 4)
    if "获得技能暴击" in text or "技能暴击" in head:
        out["spell_crit"] = True
    if m := re.search(r"最初\s*(\d+(?:\.\d+)?)\s*秒内获得不可阻挡", text):
        out["cc_immune_s"] = float(m.group(1))
    elif "不可阻挡效果" in head and "叠满" not in text:
        out["cc_immune_s"] = 99.0
    return out
