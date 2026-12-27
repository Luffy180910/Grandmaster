"""云顶截图用的：编的几局自己的对局。"""

from __future__ import annotations

import random
from collections import Counter
from pathlib import Path

from grandmaster.data.tft import Catalog
from grandmaster.data.tft.details import Details, DetailStore, TraitUse
from grandmaster.data.tft.journal import QUEUES, Game, Journal, Offer, Piece, Round, Track


def my_games(catalog: Catalog, folder: Path, n: int = 6, comps=()) -> tuple[Journal, DetailStore]:
    """名次、阵容、选过的海克斯，每个回合的金币、等级、血量，和伤害、羁绊这些。

    给了 comps（统计里的阵容）就照着它们上弈子，名字才对得上；最早的一局什么都没多记。
    """
    dice = random.Random(3)
    units = sorted((u for u in catalog.units.values() if 1 <= u.cost <= 5), key=lambda u: u.id)
    items = sorted(i for i, item in catalog.items.items() if item.icon)
    longest = sorted(catalog.augments, key=lambda a: -len(catalog.augments[a].name))  # 名字最长的也要放得下
    journal, details = Journal(folder / "tft-journal.json"), DetailStore(folder / "tft-details.json")
    now = 1_766_000_000.0
    for k in range(n):
        start, place = now - (k + 1) * 3000, 1 + k * 3 % 8
        team = [catalog.units[u.unit] for u in dice.choice(comps).comp.core] if comps and k % 4 else dice.sample(units, 9)
        pieces = tuple(Piece(u.id, dice.choice((1, 2, 2, 3)), tuple(dice.sample(items, dice.choice((0, 0, 1, 3)))))
                       for u in team)
        queue = dice.choice((1100, 1100, 1100, 1090, *QUEUES)) if comps else 1100
        journal.games.append(Game(f"编的{k}", start, start + 2200, queue, catalog.set_no or 0, place, dice.choice((7, 8, 9, 10)), pieces))
        for i, stage in enumerate(("2-1", "3-2", "4-2")):
            names = [*longest[i * 2:i * 2 + 2], dice.choice(longest)] if k == 0 else dice.sample(longest, 3)
            journal.offers.append(Offer(start + 300 * (i + 1), start + 300 * i + 330, catalog.set_no or 0, stage, tuple(names), (), names[i], i == 0))
        if k == n - 1:
            continue  # 有一局是没记每个回合的
        count = Counter(t for u in team for t in u.traits if t in catalog.traits)
        traits = [TraitUse(t, c, tier) for t, c in count.items() if (tier := sum(x.count <= c for x in catalog.traits[t].levels))]
        details.games[f"编的{k}"] = Details(dice.randint(20, 60) + (8 - place) * 18, max(0, 4 - place + dice.choice((0, 1))),
                                           dice.choice((0, 2, 7, 31, 64)), 45 - place * 2, 2200 - place * 90, "16.24", tuple(traits))
        rounds, gold, hp = [], 0, 100
        stages = [(1, b) for b in range(2, 5)] + [(a, b) for a in range(2, 8) for b in range(1, 8)]
        for i, (a, b) in enumerate(stages[:44 - place * 2]):
            gold += 5 + min(5, gold // 10) + dice.choice((0, 1, 3))
            level = min(9, 3 + (i + 4) // 5)
            spent = gold - dice.randint(0, 12) if (a, b) in ((3, 2), (4, 1), (4, 5)) or a > 4 else dice.choice((0, 0, 4, 8))
            hp -= dice.choice((0, 0, 3, 8)) + (a - 1) if a > 1 and dice.random() < 0.55 else 0
            hp = 0 if place > 1 and i == 43 - place * 2 else max(4, hp)  # 只有第一名最后还有血
            left = max(0, gold - spent)
            rounds.append(Round(f"{a}-{b}", left, gold, level, hp) if dice.random() > 0.05 else Round(f"{a}-{b}"))
            gold = left
        journal.tracks.append(Track(start + 60, start + 2100, tuple(rounds)))
    return journal, details
