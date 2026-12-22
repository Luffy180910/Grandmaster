"""海克斯三选一（有时四选一）与重随决策。

规则假设（来自英雄联盟 Wiki，2026 年）：每轮给几张同稀有度的卡，每张卡可以重随 1 次，
重随后换成一张同稀有度、当前未出现的卡；最后从场上的卡里选 1 张。

有的城邦里几张卡的稀有度不一样，重随也可能换成别的稀有度（实际截图：白银「水果化」重随成黄金「小蜜蜂」）。
这时重随的卡池按三种稀有度合在一起算。各稀有度的概率没有公开，按卡的数量等概率估计。

在这个规则下：

- **重随非最优卡没有损失**：你最终会拿当前最好的那张，换掉别的卡只会让「最大值」不变或变大。
  期望收益 = E[max(b, X)] − b，b 为当前最好卡的分数，X 为卡池中随机一张的分数。
- **重随最优卡有风险**：期望收益 = E[max(m, X)] − b，m 为其余卡里最好的。只有这个值为正才建议。
- 最好先重随非最优卡，再决定最优卡（重随完别的卡后 m 可能变大，最优卡更不值得重随）。

卡池按等概率抽取估计（实际权重未公开）。分数统一用 Δ 胜率（相对本英雄基线）。
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Iterable

from hexaram.engine.augments import AugmentModel, AugmentScore
from hexaram.engine.stats import expected_max

RARITIES = ("silver", "gold", "prismatic")
MIN_GAIN_PP = 0.1  # 期望收益低于 0.1 个百分点时不提示


@dataclass(frozen=True)
class CardAdvice:
    score: AugmentScore
    is_best: bool
    action: str  # pick | reroll | keep
    gain_pp: float  # 重随这张卡的期望收益（百分点）
    label: str


@dataclass(frozen=True)
class SelectionAdvice:
    champion_id: int
    rarity: str  # 出现最多的稀有度
    mixed: bool  # 几张卡稀有度不同，重随可能换成别的稀有度
    cards: tuple[CardAdvice, ...]  # 与输入顺序一致（从左到右）
    best_index: int
    pool_size: int
    pool_mean_pp: float
    summary: str


def card_reroll_gains(deltas: list[float], pool: list[float]) -> list[float]:
    """每张卡重随的期望收益（与 deltas 同单位）。"""
    if not deltas:
        return []
    best = max(range(len(deltas)), key=lambda i: deltas[i])
    b = deltas[best]
    gains = []
    for i, d in enumerate(deltas):
        if i == best:
            others = [x for j, x in enumerate(deltas) if j != i]
            m = max(others) if others else float("-inf")
            gains.append(expected_max(m, pool) - b if pool else 0.0)
        else:
            gains.append(expected_max(b, pool) - b if pool else 0.0)
    return gains


def advise_selection(
    model: AugmentModel,
    champion_id: int,
    offered_ids: Iterable[int],
    owned_ids: Iterable[int] = (),
    min_gain_pp: float = MIN_GAIN_PP,
    mixed: bool = False,
) -> SelectionAdvice | None:
    """mixed：这一局已经出现过稀有度混着给的情况；这次几张卡稀有度不同时自动算作是。"""
    scores = [s for s in (model.score(champion_id, aid) for aid in offered_ids) if s is not None]
    if not scores:
        return None
    rarity = Counter(s.augment.rarity for s in scores).most_common(1)[0][0]
    exclude = {s.augment.id for s in scores} | {int(a) for a in owned_ids}
    mixed = mixed or len({s.augment.rarity for s in scores}) > 1
    pool = [d for r in (RARITIES if mixed else (rarity,)) for d in model.pool_deltas(champion_id, r, exclude)]
    deltas = [s.delta for s in scores]
    gains = card_reroll_gains(deltas, pool)
    best = max(range(len(scores)), key=lambda i: deltas[i])

    cards: list[CardAdvice] = []
    free_rerolls: list[str] = []
    for i, (s, g) in enumerate(zip(scores, gains)):
        g_pp = g * 100.0
        warn = "（数据口径有偏差）" if s.unreliable else ("（该英雄少见，估计值）" if not s.available else "")
        if i == best:
            if g_pp >= min_gain_pp:
                action, label = "reroll", f"可赌重随 期望{g_pp:+.1f}%{warn}"
            else:
                action, label = "pick", f"推荐选择{warn}"
        elif g_pp >= min_gain_pp:
            action, label = "reroll", f"无损重随 期望+{g_pp:.1f}%{warn}"
            free_rerolls.append(s.augment.name)
        else:
            # 重随非最优卡没有损失，只是卡池里比最优卡更好的很少，收益可以忽略
            action, label = "keep", f"重随收益很小{warn}"
        cards.append(CardAdvice(s, i == best, action, g_pp, label))

    b = scores[best]
    summary = f"推荐「{b.augment.name}」（{b.tier} {b.delta_pp:+.1f}%）"
    if free_rerolls:
        summary += "；如果还能重随，先重随「" + "」「".join(free_rerolls) + "」，不会有损失"
    if cards[best].action == "reroll":
        summary += f"；重随完其余卡后若「{b.augment.name}」仍是最好，可考虑赌一下"
    pool_mean = sum(pool) / len(pool) * 100.0 if pool else 0.0
    return SelectionAdvice(champion_id, rarity, mixed, tuple(cards), best, len(pool), pool_mean, summary)
