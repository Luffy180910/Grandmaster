"""把云顶的名次和对局写成给玩家看的话。不依赖 Qt。"""

from __future__ import annotations

from grandmaster.engine.tft.comps import ITEM_TIERS, TIERS
from grandmaster.engine.tft.table import queue_name


def gain_text(gain: float) -> str:
    """比平均好多少名。差不到 0.01 名就不写正负号，免得出现「-0.00」。"""
    return "0.00 名" if abs(gain) < 0.005 else f"{gain:+.2f} 名"


def game_text(row) -> str:
    """一局云顶除了名次和阵容以外的数字。没记到的不写。row 见 engine/tft/table.py。"""
    d = row.details
    said = [f"打到 {row.last_stage}" if row.last_stage else "", "" if d.alive is None else f"活了 {d.alive / 60:.0f} 分钟",
            "" if d.damage is None else f"造成 {d.damage} 点伤害", "" if d.eliminated is None else f"淘汰 {d.eliminated} 人",
            "" if d.gold is None else f"剩 {d.gold} 金币"]
    parts = [f"{row.when}，{queue_name(row.game.queue)}，{row.level} 级" if row.level else f"{row.when}，{queue_name(row.game.queue)}",
             "，".join(filter(None, said)), "羁绊：" + "、".join(row.traits) if row.traits else ""]
    return "".join(f"{p}。" for p in parts if p)


def tier_range(tier: str, average: float) -> str:
    """这一档的平均名次在什么范围，写在阵容列表左边。average：这个段位的玩家平均第几名，档位是和它比的。"""
    limits = [average + limit for limit, _ in TIERS]
    names = [name for _, name in TIERS]
    if tier not in names:
        return f"{limits[-1]:.2f} 以后"
    i = names.index(tier)
    return f"{limits[i]:.2f} 以内" if i == 0 else f"{limits[i - 1]:.2f}–{limits[i]:.2f}"


def gain_range(tier: str) -> str:
    """这一档的装备比同类高多少名，写在装备列表左边。"""
    limits = {name: limit for limit, name in ITEM_TIERS}
    return f"{limits[tier]:+.2f} 以上" if tier in limits else f"不到 {ITEM_TIERS[-1][0]:+.2f}"
