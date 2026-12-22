"""把数字和建议写成给玩家看的话。不依赖 Qt。"""

from __future__ import annotations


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
