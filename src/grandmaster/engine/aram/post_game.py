"""打完一局以后，十个人各打得怎么样：谁 C，谁坑。

先按最后出的装备分清每个人主要是打伤害、扛伤害还是帮队友，再和平时这么出装、用这个英雄的人比：伤害、扛伤害、阵亡、治疗、
控制、参团各高出或低多少（平时的样子在 :mod:`grandmaster.engine.aram.usual`，用 1069 局真实海斗对局量的）。按他该干的活加权，
换算成 0 到 10 分，6 分是平常水平。

几条都是拿那 1069 局试出来的（``tools/measure_usual.py`` 不加 ``--write`` 会重新检查一遍）：

- 不能直接比谁的伤害高：出坦克装的人伤害平均低三成，帮队友的低六成，直接比就全成了坑。
- 英雄也要分开看（:func:`fair`）。亚索的伤害占比和参团平时就低，国服胜率却是最高的，不分英雄时他三局里有一局被算成坑；
  赛恩、塔姆平时数字就好看，十局里有四局被算成 C。
- 死得少最多加一点五档：躲在后面不死，伤害又不高，不算 C。治疗和控制要看英雄有没有这种技能，多了加分，少了几乎不扣。
- 十个人里不一定有人坑：分数不够低就不写，不硬找背锅的。

每一项看多重是人定的，数据里量不出来：输赢是五个人一起的，分不到每个人头上。能核对的有两样：平均分高的一方，七成三的对局是
赢家；152 局 WeGame 评过分的国服海斗里，赢的一方分最高的人七成四就是它的 MVP（只看谁伤害高是五成半，只看 KDA 不到五成）。
开团、骗技能、挡技能这些面板上看不出来，所以只当参考。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from statistics import fmean, median
from typing import Mapping, Sequence

from grandmaster.data.aram import Item
from grandmaster.data.aram.post_game import Battle, Fighter
from grandmaster.engine.aram.usual import BY_BUILD, BY_CHAMPION, FIGHTS_USUAL, SPREAD

DAMAGE, SOAK, DEATHS, HEAL, CONTROL, FIGHTS = MEASURES = range(6)  # 伤害、扛伤害、阵亡、治疗、控制、参团
BETTER = (1, 1, -1, 1, 1, 1)  # 多了是好事还是坏事
LIMITS = ((-3, 3), (-2.5, 2.5), (-2.5, 1.5), (-0.5, 2), (-0.5, 2), (-2.5, 2))  # 每一项最多扣几档、加几档
# 每一项看多重，顺序同上。后两行整体放大过，让三种人的分数拉得一样开，不然帮队友的永远评不上 C
DEALER = (0.42, 0.00, 0.28, 0.07, 0.03, 0.20)
FRONT = (0.23, 0.30, 0.25, 0.08, 0.06, 0.20)
HELPER = (0.15, 0.00, 0.32, 0.30, 0.14, 0.37)
HERO_SHARE = 0.5  # 平时就强的英雄，强出来的部分有几成算英雄的

USUAL, STEP, ZERO = 6.0, 2.7, 0.06  # 平常水平是几分、每高一档加几分、所有人加权以后平均是多少
GOOD, GREAT = 7.0, 8.5  # 本队最高分到这么高才算 C；第二名高到这个份上，也算
BAD, AWFUL = 4.0, 3.5  # 本队最低分低到这么低才算坑；倒数第二低到这个份上，也算
CARRY, BRAVE, WEAK, LUCKY, AWAY = "carry", "brave", "weak", "lucky", "away"  # C、尽力、坑、躺赢、挂机
WORTH_SAYING = 0.12  # 对分数的影响比这还小的，不拿来当理由
FEWEST_KILLS = 30  # 两边加起来人头比这还少的，看不出谁好谁坏，不评

OFFENSE = {"Damage", "SpellDamage", "AttackSpeed", "CriticalStrike", "ArmorPenetration", "MagicPenetration", "OnHit",
           "LifeSteal", "SpellVamp"}
DEFENSE = {"Health", "Armor", "SpellBlock", "MagicResist", "HealthRegen", "Tenacity"}
HELPING = {3504, 6617, 6616, 3107, 6620, 3222, 6621, 3190, 2065}  # 给队友加血、加盾、加速的装备


@dataclass(frozen=True)
class Reason:
    """分高或者分低，主要是因为哪一项。"""

    measure: int
    good: bool
    value: float  # 占全队几成；阵亡是几次
    most: bool  # 十个人里最多的
    plain: bool  # 光看数字就看得出好坏。不是的话要写「比别的安妮低」，不然「伤害只占全队 24%」读着莫名其妙


@dataclass(frozen=True)
class Grade:
    fighter: Fighter
    score: float
    mark: str  # 空的是没什么特别
    damage: float  # 占全队几成
    soak: float  # 替全队扛了几成，含被减掉的
    fights: float  # 参与了几成击杀
    reasons: tuple[Reason, ...]


@dataclass(frozen=True)
class Review:
    battle: Battle
    grades: tuple[Grade, ...]  # 分高的在前

    def side(self, ally: bool) -> tuple[Grade, ...]:
        return tuple(g for g in self.grades if g.fighter.ally == ally)

    def marked(self, *marks: str) -> tuple[Grade, ...]:
        return tuple(g for g in self.grades if g.mark in marks)


# ====================================================================== 各打了多少
def build_kind(bought: Sequence[int], items: Mapping[int, Item]) -> tuple[float, float]:
    """钱有几成花在防御上、是不是帮队友的（0 到 1）。鞋不算；攻防都加的一半一半。"""
    offense = defense = helping = total = 0.0
    for number in bought:
        item = items.get(number)
        if item is None or {"Boots", "Consumable"} & set(item.types):
            continue
        cost, types = item.total_cost, set(item.types)
        total += cost
        helping += cost * (number in HELPING)
        both = 0.5 if types & OFFENSE and types & DEFENSE else 1.0
        offense += cost * both * bool(types & OFFENSE)
        defense += cost * both * bool(types & DEFENSE)
    front = defense / (offense + defense) if offense + defense else 0.5
    return front, min(1.0, 2 * helping / total) if total else 0.0


def share(value: float, total: float) -> float:
    return value / total if total > 0 else 0.0


def amounts(battle: Battle) -> list[tuple[float, ...]]:
    """每个人前五项的多少，取对数。治疗按这一局平均承伤的一成垫底、控制按十秒垫底，不然零和一点点会差出天去。"""
    people = battle.fighters
    pain = max(1.0, fmean(f.taken for f in people))
    floor = max(1.0, fmean(f.damage for f in people) / 100)
    return [(math.log(max(f.damage, floor)), math.log(max(f.taken + f.blocked, floor)), math.log(max(f.deaths, 0.3)),
             math.log(f.heal / pain + 0.1), math.log(f.control + 10)) for f in people]


def joined(battle: Battle) -> list[float]:
    """每个人参与了本队几成击杀。"""
    kills = {ally: sum(f.kills for f in battle.fighters if f.ally == ally) for ally in (True, False)}
    return [min(1.0, share(f.kills + f.assists, kills[f.ally])) for f in battle.fighters]


# ====================================================================== 和平时比
def for_build(measure: int, kind: tuple[float, float]) -> float:
    """这么出装的人，这一项平时比一般人高多少。"""
    front, helper = kind
    a, b, c = BY_BUILD[measure]
    return a * front + b * front ** 2 + c * helper


def for_hero(measure: int, champion: int) -> float:
    """这个英雄，这一项平时比同类出装的人高多少。没量过的英雄当作 0。"""
    return BY_CHAMPION.get(champion, (0,) * len(MEASURES))[measure] / 100


def fair(measure: int, above: float, champion: int) -> float:
    """比同类高出来多少（above），再看英雄。平时就差的，差得和平时一样不怪他，打得好也不白送分；平时就强的，强出来的部分
    有一半算英雄的。"""
    sign = BETTER[measure]
    good, own = sign * above, sign * for_hero(measure, champion)
    if good < 0 and own < 0:
        good = min(0.0, good - own)
    elif good > 0 and own > 0:
        good = max(0.0, good - own * HERO_SHARE)
    return good


def compare(battle: Battle, items: Mapping[int, Item]) -> list[tuple[float, ...]]:
    """每个人每一项比同类出装的人高多少，还没看英雄。"""
    kinds = [build_kind(f.items, items) for f in battle.fighters]
    values = [(*v, j) for v, j in zip(amounts(battle), joined(battle))]
    columns = []
    for m in MEASURES:
        rest = [v[m] - for_build(m, k) for v, k in zip(values, kinds)]
        # 和这一局的中间水平比：每局长短、激烈程度都不一样。参团本来就是比例，不用
        middle = FIGHTS_USUAL if m == FIGHTS else median(rest)
        columns.append([r - middle for r in rest])
    return list(zip(*columns))


def weights(kind: tuple[float, float]) -> tuple[float, ...]:
    front, helper = kind
    tank = max(0.0, min(1.0, (front - 0.15) / 0.6))
    return tuple((d * (1 - tank) + f * tank) * (1 - helper) + h * helper for d, f, h in zip(DEALER, FRONT, HELPER))


def parts(battle: Battle, items: Mapping[int, Item]) -> list[tuple[float, ...]]:
    """每个人的分数由哪几项加起来，各是多少。"""
    out = []
    for f, above in zip(battle.fighters, compare(battle, items)):
        steps = (max(low, min(high, fair(m, above[m], f.champion) / SPREAD[m])) for m, (low, high) in enumerate(LIMITS))
        out.append(tuple(w * s for w, s in zip(weights(build_kind(f.items, items)), steps)))
    return out


# ====================================================================== 分数、说法和理由
def marks(battle: Battle, scores: Sequence[float]) -> list[str]:
    """谁 C、谁坑。一边最多各两个，也可能一个都没有。退出或者挂机的，分低才写挂机：最后几秒退的不算。"""
    out = [AWAY if f.away and s < BAD else "" for f, s in zip(battle.fighters, scores)]
    for ally in (True, False):
        won = battle.won == ally
        order = sorted((i for i, f in enumerate(battle.fighters) if f.ally == ally and not out[i]),
                       key=lambda i: (scores[i], battle.fighters[i].damage))
        for i, limit in zip(order[::-1], (GOOD, GREAT)):
            if scores[i] >= limit:
                out[i] = CARRY if won else BRAVE
        for i, limit in zip(order, (BAD, AWFUL)):
            if scores[i] < limit:
                out[i] = LUCKY if won else WEAK
    return out


def is_plain(measure: int, good: bool, value: float, deaths: float, team: int) -> bool:
    """光看这个数字，是不是也看得出好坏。deaths：十个人平均死几次；team：一边几个人。"""
    if measure == DEATHS:
        return value <= 0.85 * deaths if good else value >= 1.1 * deaths
    if measure == FIGHTS:
        return value >= 0.70 if good else value <= 0.58
    return value * team >= 1.1 if good else value * team <= 0.9


def why(part: Sequence[float], shown: Sequence[float], than_usual: Sequence[float], most: Sequence[bool], mark: str,
        deaths: float, team: int) -> tuple[Reason, ...]:
    """影响分数最大的两项。评成 C 的只说好的，评成坑的只说差的。than_usual：比别人用这个英雄时高多少。"""
    want = {CARRY: 1, BRAVE: 1, WEAK: -1, LUCKY: -1}.get(mark, 0)
    out = []
    for m in sorted(MEASURES, key=lambda m: -abs(part[m])):
        good = part[m] > 0
        plain = is_plain(m, good, shown[m], deaths, team)
        true = plain or (BETTER[m] * than_usual[m] > 0) == good
        if abs(part[m]) >= WORTH_SAYING and part[m] * want >= 0 and true:
            out.append(Reason(m, good, shown[m], most[m], plain))
    return tuple(sorted(out[:2], key=lambda r: r.measure))


def review(battle: Battle, items: Mapping[int, Item]) -> Review | None:
    """人头太少的不评，返回 None。"""
    people, fights = battle.fighters, joined(battle)
    if sum(f.kills for f in people) < FEWEST_KILLS:
        return None
    every, above = parts(battle, items), compare(battle, items)
    scores = [round(max(0.0, min(10.0, USUAL + STEP * (sum(p) - ZERO))), 1) for p in every]
    amount = [(f.damage, f.taken + f.blocked, f.deaths, f.heal, f.control) for f in people]
    top = [max(column) for column in zip(*amount)]
    sides = {ally: [a for a, f in zip(amount, people) if f.ally == ally] for ally in (True, False)}
    deaths = fmean(f.deaths for f in people)
    grades = []
    for f, part, over, own, joins, score, mark in zip(people, every, above, amount, fights, scores, marks(battle, scores)):
        team = sides[f.ally]
        shown = [share(v, sum(column)) for v, column in zip(own, zip(*team))] + [joins]
        shown[DEATHS] = f.deaths
        than_usual = [over[m] - for_hero(m, f.champion) for m in MEASURES]
        most = [v == t > 0 for v, t in zip(own, top)] + [False]
        grades.append(Grade(f, score, mark, shown[DAMAGE], shown[SOAK], joins,
                            why(part, shown, than_usual, most, mark, deaths, len(team))))
    return Review(battle, tuple(sorted(grades, key=lambda g: (g.score, g.damage), reverse=True)))
