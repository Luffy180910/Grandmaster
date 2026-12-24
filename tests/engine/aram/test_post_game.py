"""谁 C、谁坑：和同类出装、同一个英雄比；不硬找背锅的，不冤枉坦克和辅助，也不奖励躲着不打的。"""

import pytest

from grandmaster.data.aram import Item
from grandmaster.data.aram.post_game import from_screen
from grandmaster.engine.aram import post_game as engine
from grandmaster.engine.aram.post_game import (
    AWAY,
    BRAVE,
    CARRY,
    CONTROL,
    DAMAGE,
    DEATHS,
    FIGHTS,
    HEAL,
    LUCKY,
    MEASURES,
    SOAK,
    USUAL,
    WEAK,
    build_kind,
    fair,
    review,
)
from grandmaster.engine.aram.usual import BY_BUILD, BY_CHAMPION, SPREAD
from tests.data.aram.post_game_raw import DEALER, FRONT, screen, ten

HELPER = (6617, 3504)
ITEMS = {i: Item(i, str(i), types=types, total_cost=cost) for i, types, cost in (
    (3031, ("Damage", "CriticalStrike"), 3500), (3036, ("Damage", "ArmorPenetration"), 3300), (3006, ("Boots", "AttackSpeed"), 1100),
    (3065, ("Health", "SpellBlock"), 2700), (3075, ("Health", "Armor"), 2450), (3047, ("Boots", "Armor"), 1200),
    (3053, ("Health", "Damage"), 3200), (2003, ("Consumable", "HealthRegen"), 50),
    (6617, ("Health", "SpellDamage"), 2200), (3504, ("SpellDamage", "AttackSpeed"), 2200))}
YASUO, TAHM, RENATA = 157, 223, 888


def grade(won: bool = True, **changes):
    """改几个人，评一遍。返回 Review 和按原来次序排的十个 Grade。"""
    battle = from_screen(screen(ten(**changes), won=won))
    result = review(battle, ITEMS)
    by_fighter = {id(g.fighter): g for g in result.grades}
    return result, [by_fighter[id(f)] for f in battle.fighters]


def reasons(g) -> list[tuple[int, bool]]:
    return [(r.measure, r.good) for r in g.reasons]


# ---------------------------------------------------------------------- 分清是哪种人
def test_kind_follows_the_money():
    assert build_kind(DEALER, ITEMS) == (0.0, 0.0) and build_kind(FRONT, ITEMS) == (1.0, 0.0)  # 鞋不算
    assert build_kind((3031, 3047), ITEMS) == (0.0, 0.0) and build_kind((3065, 3006), ITEMS) == (1.0, 0.0)
    assert build_kind((3053,), ITEMS) == (0.5, 0.0)  # 攻防都加的一半一半
    assert build_kind((3053, 3031), ITEMS)[0] == pytest.approx(1600 / 6700)
    front, helper = build_kind((3031, 3065), ITEMS)
    assert front == pytest.approx(2700 / 6200) and helper == 0.0
    assert build_kind(HELPER, ITEMS)[1] == 1.0 and build_kind((6617, 3031, 3036), ITEMS)[1] == pytest.approx(4400 / 9000)
    assert build_kind((), ITEMS) == build_kind((2003, 424242), ITEMS) == (0.5, 0.0)  # 什么都没出、不认识的装备


# ---------------------------------------------------------------------- 分数
def test_ten_alike_are_all_ordinary():
    result, grades = grade()
    assert {g.score for g in grades} == {grades[0].score} and abs(grades[0].score - USUAL) < 0.5
    assert all(g.mark == "" for g in grades) and result.marked(CARRY, WEAK) == ()


def test_tanks_and_helpers_are_not_blamed_for_low_damage():
    """坦克装的伤害低、扛得多，帮队友的伤害更低：是平常的样子，和出输出装的一样算平常。"""
    tank = dict(items=FRONT, damage=30_000, taken=90_000, blocked=150_000)
    helper = dict(items=HELPER, damage=15_000, heal=30_000, kda=(3, 7, 33), taken=25_000, blocked=20_000)
    _, grades = grade(p1=tank, p2=helper, p6=tank, p7=helper)
    assert all(abs(g.score - USUAL) < 1.5 and g.mark == "" for g in grades)
    _, same_numbers = grade(p1={**tank, "items": DEALER, "taken": 40_000, "blocked": 40_000})  # 同样的伤害，出输出装就是低了
    assert same_numbers[1].score < grades[1].score - 0.5


def test_more_of_each_good_thing_scores_higher():
    base = grade()[1][3].score
    better = [dict(damage=60_000), dict(kda=(10, 6, 23)), dict(kda=(14, 10, 29)), dict(heal=25_000), dict(control=70)]
    for change in better:
        assert grade(p3=change)[1][3].score > base, change
    worse = [dict(damage=22_000), dict(kda=(10, 16, 23)), dict(kda=(5, 10, 10))]
    for change in worse:
        assert grade(p3=change)[1][3].score < base, change
    front = dict(items=FRONT, taken=70_000, blocked=90_000)
    assert grade(p3={**front, "taken": 110_000, "blocked": 150_000})[1][3].score > grade(p3=front)[1][3].score


def test_hiding_does_not_make_a_carry():
    """一次不死但伤害低，比多死几次、伤害高的分低。死得再少，加的也有上限。"""
    _, grades = grade(p1=dict(kda=(5, 1, 18), damage=24_000), p2=dict(kda=(20, 12, 20), damage=80_000))
    assert grades[2].score > grades[1].score and grades[2].mark == CARRY and grades[1].mark != CARRY
    few, none = (grade(p1=dict(kda=(10, n, 20)))[1][1].score for n in (3, 0))
    assert few == none


def test_scores_stay_between_zero_and_ten():
    _, grades = grade(p1=dict(damage=900_000, kda=(60, 0, 10), heal=900_000, control=900),
                      p6=dict(damage=0, kda=(0, 40, 0), taken=0, blocked=0, heal=0, control=0))
    assert grades[1].score == 10 and grades[6].score == 0


def test_one_star_does_not_drag_everyone_else_down():
    """一个人打出五倍伤害，别的人占全队的比例都会变小，但他们没有打得更差。"""
    base, star = grade()[1], grade(p1=dict(damage=200_000))[1]
    assert all(abs(star[i].score - base[i].score) <= 0.1 for i in range(10) if i != 1)


# ---------------------------------------------------------------------- 英雄平时的样子
def test_a_champion_is_not_blamed_for_its_usual_numbers():
    own = BY_CHAMPION[YASUO][FIGHTS] / 100
    assert own < 0 and BY_CHAMPION[YASUO][DAMAGE] < 0
    assert fair(FIGHTS, own, YASUO) == 0 and fair(FIGHTS, own / 2, YASUO) == 0  # 和平时一样、比平时好，都不扣
    assert fair(FIGHTS, own - 0.2, YASUO) == pytest.approx(-0.2)  # 比平时还差的部分照扣
    assert fair(FIGHTS, 0.1, YASUO) == pytest.approx(0.1)  # 打得好照算，但不会因为平时差就多给
    assert fair(FIGHTS, own - 0.2, 9001) == pytest.approx(own - 0.2)  # 没量过的英雄按同类算


def test_a_strong_champion_owns_half_of_its_edge():
    own = BY_CHAMPION[TAHM][SOAK] / 100
    assert own > 0.1
    assert fair(SOAK, own, TAHM) == pytest.approx(own / 2) and fair(SOAK, own / 4, TAHM) == 0
    assert fair(SOAK, -0.3, TAHM) == pytest.approx(-0.3)


def test_dying_less_is_the_good_direction():
    assert fair(DEATHS, -0.3, 9001) == pytest.approx(0.3) and fair(DEATHS, 0.3, 9001) == pytest.approx(-0.3)


# ---------------------------------------------------------------------- 谁 C 谁坑
GREAT, GOOD = dict(damage=95_000, kda=(28, 6, 20)), dict(damage=62_000, kda=(17, 9, 25))
POOR, AWFUL = dict(damage=19_000, kda=(4, 15, 11)), dict(damage=9_000, kda=(2, 18, 8))


def test_names_depend_on_who_won():
    _, won = grade(True, p1=GREAT, p2=AWFUL, p6=GREAT, p7=AWFUL)
    assert [won[i].mark for i in (1, 2, 6, 7)] == [CARRY, LUCKY, BRAVE, WEAK]
    _, lost = grade(False, p1=GREAT, p2=AWFUL, p6=GREAT, p7=AWFUL)
    assert [lost[i].mark for i in (1, 2, 6, 7)] == [BRAVE, WEAK, CARRY, LUCKY]


def test_no_scapegoat_when_nobody_was_bad():
    result, grades = grade(False, p1=dict(damage=33_000), p2=dict(kda=(8, 12, 18)))
    assert min(g.score for g in grades) >= engine.BAD and result.marked(WEAK, LUCKY) == ()


def test_at_most_two_of_each_on_a_side():
    result, _ = grade(p0=GREAT, p1=GREAT, p2=GREAT, p5=AWFUL, p6=AWFUL, p7=AWFUL)
    assert len(result.marked(CARRY)) == 2 and len(result.marked(WEAK)) == 2


def test_a_second_carry_needs_a_higher_score():
    result, grades = grade(p1=GREAT, p2=GOOD)
    assert engine.GOOD <= grades[2].score < engine.GREAT and result.marked(CARRY) == (grades[1],)
    result, grades = grade(p2=GOOD)
    assert result.marked(CARRY) == (grades[2],)


def test_a_second_scapegoat_needs_a_lower_score():
    mild = dict(damage=28_000, kda=(8, 13, 18))
    result, grades = grade(p6=AWFUL, p7=mild)
    assert engine.AWFUL <= grades[7].score < engine.BAD and result.marked(WEAK) == (grades[6],)
    result, grades = grade(p7=mild)
    assert result.marked(WEAK) == (grades[7],)


def test_afk_is_not_called_bad_play():
    result, grades = grade(p6={**AWFUL, "leaver": True}, p7=AWFUL)
    assert grades[6].mark == AWAY and grades[7].mark == WEAK and grades[6] not in result.marked(WEAK)
    _, grades = grade(p6={**GREAT, "leaver": True})  # 最后几秒退的，照常评
    assert grades[6].mark == BRAVE


def test_too_few_kills_say_nothing():
    quiet = {f"p{i}": dict(kda=(2, 2, 4)) for i in range(10)}
    assert review(from_screen(screen(ten(**quiet))), ITEMS) is None


def test_best_first_and_split_by_side():
    result, _ = grade(p1=GREAT, p7=AWFUL)
    scores = [g.score for g in result.grades]
    assert scores == sorted(scores, reverse=True) and result.grades[0].fighter.champion == 9002
    assert [len(result.side(ally)) for ally in (True, False)] == [5, 5]
    assert all(g.fighter.ally for g in result.side(True))


# ---------------------------------------------------------------------- 理由
def test_reasons_match_the_name():
    """评成 C 的只说好的，评成坑的只说差的，最多两条。"""
    _, grades = grade(p1={**GREAT, "kda": (28, 14, 20)}, p6={**AWFUL, "kda": (2, 5, 8)})
    assert grades[1].mark == CARRY and reasons(grades[1])[0] == (DAMAGE, True) and all(good for _, good in reasons(grades[1]))
    assert grades[6].mark == WEAK and not any(good for _, good in reasons(grades[6]))
    _, grades = grade(p6=AWFUL)  # 伤害低、死得多、参团少，三样都差，只说最要紧的两样
    assert len(grades[6].reasons) == 2


def test_ordinary_players_get_both_sides():
    _, grades = grade(p1=dict(damage=62_000, kda=(10, 17, 20)))
    assert grades[1].mark == "" and reasons(grades[1]) == [(DAMAGE, True), (DEATHS, False)]
    first = grades[1].reasons[0]
    assert first.value == pytest.approx(62 / 222) and first.most and first.plain
    assert grades[1].reasons[1].value == 17 and grades[1].reasons[1].most


def test_a_number_that_looks_fine_is_compared_with_others_instead():
    """帮队友的打出全队 18% 的伤害，对他来说很高，但光写「占全队 18%」看不出好在哪。"""
    _, grades = grade(p1=dict(items=HELPER, damage=36_000, kda=(8, 8, 34)))
    damage = next(r for r in grades[1].reasons if r.measure == DAMAGE)
    assert damage.good and not damage.plain and damage.value == pytest.approx(36 / 196)
    dying = next(r for r in grades[1].reasons if r.measure == DEATHS)
    assert not dying.good and not dying.plain  # 死 8 次不多，但帮队友的平时死得更少


def test_no_reason_that_is_not_true():
    """半肉的泰达米尔扛得比同类出装的多，但没有别的泰达米尔多，占全队也不到两成：加了分，但不能写「承伤比别的泰达米尔高」。"""
    front = dict(items=FRONT, taken=100_000, blocked=160_000)
    _, grades = grade(p0=front, p2=front, p3=front, p4=front, p1=dict(items=(3053,), champion=23, taken=100_000, blocked=154_000))
    assert grades[1].soak * 5 < 1.1 and grades[1].score > grades[0].score
    assert SOAK not in [r.measure for r in grades[1].reasons]
    other = grade(p0=front, p2=front, p3=front, p4=front, p1=dict(items=(3053,), taken=100_000, blocked=154_000))[1]
    assert (SOAK, True) in reasons(other[1])  # 换成没量过的英雄，这句话就是真的


# ---------------------------------------------------------------------- 量出来的数
def test_usual_numbers_are_whole_and_sane():
    assert len(BY_BUILD) == len(SPREAD) == len(MEASURES) and all(s > 0 for s in SPREAD)
    assert len(BY_CHAMPION) > 150 and all(len(row) == len(MEASURES) for row in BY_CHAMPION.values())
    assert all(abs(v) <= 150 for row in BY_CHAMPION.values() for v in row)
    assert BY_BUILD[SOAK][0] > 0 > BY_BUILD[DAMAGE][1] and BY_BUILD[DAMAGE][2] < 0  # 坦克扛得多伤害低，帮队友的伤害低
    assert BY_BUILD[HEAL][0] > 0 and BY_BUILD[CONTROL][0] > 0
    assert BY_CHAMPION[16][HEAL] > 30 and BY_CHAMPION[14][SOAK] > 30  # 索拉卡治疗多，赛恩扛得多
