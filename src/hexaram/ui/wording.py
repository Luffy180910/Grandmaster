"""把数字和建议写成给玩家看的话。不依赖 Qt。"""

from __future__ import annotations

from hexaram.engine import CardAdvice, SelectionAdvice


def games_text(n: int) -> str:
    return f"{n / 10000:.1f} 万局" if n >= 10000 else f"{n} 局"


def reroll_text(advice, bold: bool = False) -> str:
    """掷骰子的期望，写成一句人话。换得回来和换不回来差不多时只说一个数。"""
    gain, mean = (f"{v:+.1f}%" for v in (advice.reroll_gain_pp, advice.reroll_mean_pp))
    if bold:
        gain, mean = f"<b>{gain}</b>", f"<b>{mean}</b>"
    text = f"掷一次骰子，胜率平均变化 {gain}。新英雄更差时，可以从替补席把旧英雄换回来"
    if abs(advice.reroll_gain_pp - advice.reroll_mean_pp) < 0.15:
        return text + "。"
    return text + f"；要是旧英雄被别人拿走，平均是 {mean}。"


def band_text(gap) -> str:
    """分段对比的短句：高分段和娱乐局谁用得更好、差多少。"""
    return f"{'高分段' if gap.favors_high else '娱乐局'}用得更好（差 {abs(gap.gap_pp):.1f}%）"


def round_text(advice: SelectionAdvice) -> str:
    """「按第 2 轮会出的卡算重随」；不知道第几轮时为空。"""
    return f"按第 {advice.round_no} 轮会出的卡算重随" if advice.round_no else ""


def mixed_text(advice: SelectionAdvice) -> str:
    """几张卡稀有度不同时，说明为什么不能直接比胜率。"""
    if not advice.mixed:
        return ""
    if len({c.score.augment.rarity for c in advice.cards}) < 2:
        return "这一局的卡会混着稀有度出，重随也可能换成别的稀有度"
    return "几张卡稀有度不同，胜率不能直接比，已经按稀有度折算（估计值）"


def edge_text(card: CardAdvice) -> str:
    """「棱彩多算 1.9%」；不用折算时为空。"""
    return f"{card.score.augment.rarity_label}多算 {card.edge_pp:.1f}%" if card.edge_pp >= 0.05 else ""
