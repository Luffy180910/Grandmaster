"""海克斯三选一（有时四选一）与重随决策。

规则假设（来自英雄联盟 Wiki，2026 年）：每轮给几张同稀有度的卡，每张卡可以重随 1 次，
重随后换成一张同稀有度的卡；出现过的海克斯这一局不会再出；最后从场上的卡里选 1 张。
有些海克斯只在特定的几轮出（见 :mod:`~grandmaster.engine.aram.rounds`），重随的卡池按现在是第几轮来算。

有的城邦里几张卡的稀有度不一样，重随也可能换成别的稀有度（实际截图：白银「水果化」重随成黄金「小蜜蜂」）。
这时有两处不同：

- 不同稀有度的 Δ 不能直接比，先按这一轮的稀有度差距折算再比；
- 重随的卡池是三种稀有度合在一起，每种的概率按这一轮正常出现的概率估。

在这个规则下：

- **重随非最优卡没有损失**：你最终会拿当前最好的那张，换掉别的卡只会让「最大值」不变或变大。
  期望收益 = E[max(b, X)] − b，b 为当前最好卡的分数，X 为卡池中随机一张的分数。
- **重随最优卡有风险**：期望收益 = E[max(m, X)] − b，m 为其余卡里最好的。只有这个值为正才建议。
- 最好先重随非最优卡，再决定最优卡（重随完别的卡后 m 可能变大，最优卡更不值得重随）。

同一种稀有度里按等概率抽取估计（实际权重未公开）。分数统一用 Δ 胜率（相对本英雄基线）。
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Iterable

from grandmaster.engine.aram.augments import AugmentModel, AugmentScore
from grandmaster.engine.aram.rounds import RARITIES, appears, rarity_edge, rarity_share
from grandmaster.engine.aram.stats import expected_max

MIN_GAIN_PP = 0.1  # 期望收益低于 0.1 个百分点时不提示


@dataclass(frozen=True)
class CardAdvice:
    score: AugmentScore
    is_best: bool
    action: str  # pick | reroll | keep
    gain_pp: float  # 重随这张卡的期望收益（百分点）
    label: str
    edge_pp: float = 0.0  # 几张卡稀有度不同时，这张比最低的那档多算了几个百分点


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
    round_no: int | None = None  # 第几次选海克斯；不知道时为空


Pools = list[tuple[float, list[float]]]  # 每种稀有度的（概率，卡池里各张的分数）


def _expected_max(threshold: float, pools: Pools) -> float:
    """先按概率抽稀有度，再在里面等概率抽一张。没有卡的稀有度不算。"""
    pools = [(w, p) for w, p in pools if w > 0 and p]
    total = sum(w for w, _ in pools)
    return sum(w * expected_max(threshold, p) for w, p in pools) / total if total else threshold


def card_reroll_gains(deltas: list[float], pool: list[float] | Pools) -> list[float]:
    """每张卡重随的期望收益（与 deltas 同单位）。pool 可以是一组分数，也可以按稀有度分开给。"""
    if not deltas:
        return []
    pools: Pools = pool if pool and isinstance(pool[0], tuple) else [(1.0, list(pool))]
    has_pool = any(w > 0 and p for w, p in pools)
    best = max(range(len(deltas)), key=lambda i: deltas[i])
    b = deltas[best]
    gains = []
    for i in range(len(deltas)):
        if i == best:
            others = [x for j, x in enumerate(deltas) if j != i]
            m = max(others) if others else float("-inf")
            gains.append(_expected_max(m, pools) - b if has_pool else 0.0)
        else:
            gains.append(_expected_max(b, pools) - b if has_pool else 0.0)
    return gains


def advise_selection(
    model: AugmentModel,
    champion_id: int,
    offered_ids: Iterable[int],
    owned_ids: Iterable[int] = (),
    min_gain_pp: float = MIN_GAIN_PP,
    mixed: bool = False,
    round_no: int | None = None,
    seen_ids: Iterable[int] = (),
    prev_rarity: str | None = None,
    prev_rarities: tuple[str, ...] = (),
) -> SelectionAdvice | None:
    """
    :param mixed: 这一局已经出现过稀有度混着给的情况；这次几张卡稀有度不同时自动算作是。
    :param round_no: 第几次选海克斯（1～4），决定重随的卡池与分轮次评分；不知道时不按轮次筛。
    :param seen_ids: 这一局出现过的海克斯，不会再出。
    :param prev_rarity: 上一轮的稀有度（缺少更早历史时降级使用相邻转移）。
    :param prev_rarities: 前面所有轮次的完整稀有度序列（优先用 81 条完整序列算条件概率）。
    """
    owned = tuple(int(a) for a in owned_ids)
    scores = [
        s
        for s in (model.score(champion_id, aid, round_no=round_no, owned_ids=owned) for aid in offered_ids)
        if s is not None
    ]
    if not scores:
        return None
    rarity = Counter(s.augment.rarity for s in scores).most_common(1)[0][0]
    exclude = {s.augment.id for s in scores} | set(owned) | {int(a) for a in seen_ids}
    mixed = mixed or len({s.augment.rarity for s in scores}) > 1
    edge = rarity_edge(round_no) if mixed else dict.fromkeys(RARITIES, 0.0)
    lowest = min(edge.get(s.augment.rarity, 0.0) for s in scores)  # 以这次出现的最低稀有度为准
    edge = {r: v - lowest for r, v in edge.items()}
    share = (
        rarity_share(
            round_no,
            prev_rarity=prev_rarity,
            transitions=model.ds.rarity_transitions,
            prev_rarities=prev_rarities or None,
            sequences=model.ds.rarity_sequences or None,
        )
        if mixed
        else {rarity: 1.0}
    )
    aug_stages = model.ds.augment_stages or None
    pools: Pools = [
        (
            w,
            [
                s.delta + edge.get(r, 0.0)
                for s in model.pool(champion_id, r, exclude, round_no=round_no)
                if appears(s.augment.id, round_no, augment_stages=aug_stages)
            ],
        )
        for r, w in share.items()
    ]
    deltas = [s.delta + edge.get(s.augment.rarity, 0.0) for s in scores]
    gains = card_reroll_gains(deltas, pools)
    best = max(range(len(scores)), key=lambda i: deltas[i])

    cards = []
    for i, (s, gain) in enumerate(zip(scores, gains)):
        action, label = _what_to_do(s, i == best, gain * 100.0, min_gain_pp)
        cards.append(CardAdvice(s, i == best, action, gain * 100.0, label, edge.get(s.augment.rarity, 0.0) * 100.0))
    pool = [d for _, p in pools for d in p]
    pool_mean = sum(pool) / len(pool) * 100.0 if pool else 0.0
    return SelectionAdvice(champion_id, rarity, mixed, tuple(cards), best, len(pool), pool_mean, _summary(cards, best), round_no)


def _what_to_do(score: AugmentScore, is_best: bool, gain_pp: float, min_gain_pp: float) -> tuple[str, str]:
    """这张卡该怎么办（pick / reroll / keep），卡上写什么。"""
    warn = "（口径偏差）" if score.unreliable else "" if score.available else "（估）"
    worth = gain_pp >= min_gain_pp
    if is_best:
        return ("reroll", f"可赌重随 (+{gain_pp:.1f}%){warn}") if worth else ("pick", f"直接拿{warn}")
    # 重随非最优卡没有损失，只是卡池里比最优卡更好的很少时，收益可以忽略
    return ("reroll", f"先重随 (+{gain_pp:.1f}%){warn}") if worth else ("keep", f"不必重随{warn}")


def _summary(cards: list[CardAdvice], best: int) -> str:
    top = cards[best].score
    name = top.augment.name
    link = f" · {top.links[0]}" if top.links else ""
    text = f"推荐拿「{name}」（{top.tier} {top.delta_pp:+.1f}%{link}）"
    if free := [c.score.augment.name for c in cards if c.action == "reroll" and not c.is_best]:
        text += "；先重随「" + "」「".join(free) + "」（不会有损失）"
    if cards[best].action == "reroll":
        text += f"；其余重随完仍不满意再赌「{name}」"
    return text
