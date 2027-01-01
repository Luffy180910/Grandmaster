"""桌宠什么时候开口、说什么：只说发生过的事，数字说得对，不啰嗦。"""

import random

import pytest

from grandmaster.data.tft.journal import Game, Round
from grandmaster.engine.tft.pet import STALE_S, Chatter, last_place, needs
from grandmaster.engine.tft.pet_lines import TOPICS

ALWAYS = {"stage", "hp", "gold", "level"}
EXTRA = {"after_win": {"place"}, "after_top4": {"place"}, "after_low": {"place"},
         **dict.fromkeys(("small_hit", "hit", "big_hit", "losing", "broke_streak", "greedy_gold",
                          "below_40", "below_20", "below_10", "out"), {"lost", "was", "n"}),
         **dict.fromkeys(("kept", "streak", "broke_losing", "healed", "stage", "late_stage",
                          "minutes", "econ_heavy"), {"n"}),
         **dict.fromkeys(("spent", "broke"), {"spent", "peak"})}


class Play:
    """按顺序把看到的数字喂进去，每半秒一次，记下它说了什么。"""

    def __init__(self, talk="normal", last=None):
        self.chatter, self.last = Chatter(talk, random.Random(3)), last
        self.began = self.at = 1000.0
        self.said = []

    def show(self, stage, gold=None, level=None, hp=None, peak=None, seconds=30.0):
        for _ in range(round(seconds * 2)):
            now = Round(stage, gold, gold if peak is None else peak, level, hp)
            say = self.chatter.see(self.began, now, self.at, self.last)
            if say is not None:
                self.said.append(say)
            self.at += 0.5
        return self

    @property
    def lines(self):
        return [s.text for s in self.said if s.text]


@pytest.fixture
def topics(monkeypatch):
    """不看具体哪一句，只看说的是哪种话、用的什么数字。"""
    monkeypatch.setattr(Chatter, "_line", lambda self, topic, facts: " ".join([topic, *(
        f"{k}={facts[k]}" for k in ("n", "lost", "spent", "place") if k in facts)]))


# ---------------------------------------------------------------------- 台词
def test_lines_stay_character_agnostic_and_clean():
    """台词不提自己长什么样（换了角色还能用），也不用感叹号。"""
    looks = ("罐", "硬币", "草帽")
    for name, topic in TOPICS.items():
        for line in topic.lines:
            assert not [w for w in (*looks, "！", "!") if w in line], (name, line)


def test_every_line_can_be_filled_in():
    for name, topic in TOPICS.items():
        assert topic.mood in ("normal", "happy", "hurt", "wow") and topic.weight in (1, 2, 3)
        assert len(set(topic.lines)) == len(topic.lines) >= 4, name
        for line in topic.lines:
            assert needs(line) <= ALWAYS | EXTRA.get(name, set()), (name, line)
            assert len(line.format(**dict.fromkeys(needs(line), 88))) <= 20, line


def test_uses_every_line_before_repeating_one():
    chatter = Chatter(rng=random.Random(1))
    facts = {"level": 7}
    first = [chatter._line("level", facts) for _ in TOPICS["level"].lines]
    assert len(set(first)) == len(first)
    assert chatter._line("level", facts) != first[-1]


def test_skips_lines_whose_number_was_not_read():
    chatter = Chatter(rng=random.Random(1))
    said = {chatter._line("stage", {"n": 3, "stage": "3-1"}) for _ in range(40)}
    assert said == {line.format(n=3) for line in TOPICS["stage"].lines if needs(line) == {"n"}}


# ---------------------------------------------------------------------- 见面和分开
@pytest.mark.parametrize("stage, last, topic", [
    ("1-1", None, "start"), ("1-3", 1, "after_win place=1"), ("1-2", 4, "after_top4 place=4"),
    ("1-2", 7, "after_low place=7"), ("4-2", 1, "late place=1")])
def test_greets_once(topics, stage, last, topic):
    assert Play(last=last).show(stage, 3, 2, 100).lines == [topic]


def test_a_new_game_gets_a_new_greeting(topics):
    p = Play("quiet").show("2-1", 10, 4, 100)
    p.began = p.at
    assert p.show("1-1", 0, 1, 100).lines == ["late", "start"]


def test_only_a_game_that_just_ended_counts_as_the_last_one():
    def game(end, queue=1100):
        return Game("A", end - 1800, end, queue, 19, 3, 8, ())

    assert last_place([game(1000.0), game(10.0)], 1300.0) == 3
    assert last_place([game(1000.0)], 1000.0 + 13 * 60) is None  # 中间可能还打过一局，只是还没记到
    assert last_place([game(1000.0)], 900.0) is None  # 先出局的，那一局还没打完就开了这一局
    assert last_place([game(1000.0, queue=1160)], 1300.0) is None  # 双人作战的名次不是一回事
    assert last_place([], 1300.0) is None


# ---------------------------------------------------------------------- 血量
def test_a_falling_number_is_told_once_from_top_to_bottom():
    """血是一点点掉下去的，等它停下来，说一共掉了多少。"""
    p = Play().show("2-2", hp=88)
    p.said.clear()
    p.show("2-2", hp=83, seconds=1).show("2-2", hp=78, seconds=1).show("2-2", hp=74)
    (say,) = p.said
    assert say.mood == "hurt" and ("14" in say.text or "74" in say.text)


def test_big_and_small_hits(topics):
    p = Play("chatty").show("2-1", hp=100).show("2-2", hp=97).show("2-5", hp=80).show("2-6", hp=71)
    assert [x for x in p.lines if "hit" in x] == ["small_hit n=1 lost=3", "big_hit n=2 lost=17"]
    assert "losing n=3 lost=9" in p.lines


def test_running_low_is_told_once_for_each_line_crossed(topics):
    p = Play("quiet").show("3-1", hp=60).show("3-2", hp=39).show("3-3", hp=33).show("3-5", hp=12).show("3-6", hp=9)
    assert [x.split()[0] for x in p.lines] == ["late", "below_40", "below_20", "below_10"]


def test_says_goodbye_even_when_the_numbers_are_gone(topics):
    """出局的那一下，结算画面会把数字盖住。"""
    p = Play("quiet").show("5-3", hp=8).show("5-3", hp=0, seconds=0.5)
    assert p.chatter.speak(p.at + 2).text.startswith("out")


def test_counts_only_real_fights(topics):
    """选秀和野怪的回合不会掉血，不能算「连着几场没掉血」。"""
    p = Play()
    for stage in ("2-1", "2-2", "2-3", "2-4", "2-5", "2-6"):
        p.show(stage, hp=100)
    assert [x for x in p.lines if "streak" in x] == ["streak n=3"]  # 2-2、2-3、2-5 三场


def test_blood_that_drops_a_moment_late_is_not_called_unhurt(topics):
    p = Play("chatty").show("2-1", hp=100).show("2-2", hp=100)
    p.said.clear()
    p.show("2-3", hp=100, seconds=1).show("2-3", hp=92)
    assert not [x for x in p.lines if "kept" in x] and "hit n=1 lost=8" in p.lines


# ---------------------------------------------------------------------- 金币、等级
def test_fifty_gold_is_told_again_only_after_spending(topics):
    p = Play().show("3-1", 44, 6).show("3-2", 53, 6).show("3-3", 61, 6)
    assert [x for x in p.lines if "rich" in x] == ["rich"]
    p.show("3-5", 12, 6, peak=61).show("3-6", 25, 6).show("4-1", 55, 6)
    assert [x.split()[0] for x in p.lines if "rich" in x or "spent" in x] == ["rich", "spent", "rich"]


def test_spending_is_told_when_it_stops(topics):
    """连着点刷新，金币一路往下掉：停下来才说，说的是一共花了多少。"""
    p = Play().show("4-1", 52, 7)
    for gold in range(50, 2, -2):
        p.show("4-1", gold, 7, peak=52, seconds=0.5)
    assert not [x for x in p.lines if "spent" in x]
    p.show("4-1", 4, 7, peak=52)
    assert [x for x in p.lines if "spent" in x] == ["spent spent=48"]


def test_income_right_after_spending_does_not_change_what_was_spent():
    """花完马上换了回合、发了钱，说的还是花完那一刻剩多少。"""
    p = Play().show("4-1", 52, 7)
    p.said.clear()
    p.show("4-1", 3, 7, peak=52, seconds=1).show("4-2", 13, 7)
    (line,) = p.lines
    assert "13" not in line


def test_what_i_already_had_is_not_news(topics):
    p = Play("chatty").show("4-1", 55, 8, 64, seconds=20)
    assert p.lines == ["late"]


# ---------------------------------------------------------------------- 话多少
def play_one_game(talk):
    """一局 35 分钟左右：有赢有输，存满过，花光过，升到 8 级。"""
    p, hp, gold, level = Play(talk), 100, 0, 1
    for a, last in ((1, 4), (2, 7), (3, 7), (4, 7), (5, 7)):
        for b in range(1, last + 1):
            level = min(8, max(level, a + 2 + (b > 4)))
            gold = min(60, gold + 5) if (a, b) != (4, 2) else 4
            p.show(f"{a}-{b}", gold, level, hp, peak=max(gold, 54 if (a, b) == (4, 2) else 0), seconds=45)
            if a > 1 and b in (2, 5, 6):
                hp -= a + 4
                p.show(f"{a}-{b}", gold, level, hp, seconds=15)
    return p


def test_talks_as_much_as_asked():
    quiet, normal, chatty = (len(play_one_game(talk).lines) for talk in ("quiet", "normal", "chatty"))
    assert 1 <= quiet <= 6 < normal <= 24 < chatty <= 60, (quiet, normal, chatty)


def test_one_line_a_round_and_not_back_to_back(topics):
    p = Play().show("3-1", 20, 6, 80)
    p.said.clear()
    p.show("3-2", 20, 7, 80, seconds=4).show("3-2", 20, 7, 66)  # 刚说完升级又掉血：不说话，只换个表情
    assert [s.text.split(" ")[0] for s in p.said] == ["level", ""] and p.said[1].mood == "hurt"


def test_old_news_is_dropped(topics):
    """掉完血马上选海克斯，选完已经过了半分钟，不再提了。"""
    p = Play().show("3-1", hp=80).show("3-1", hp=64, seconds=0.5)
    p.said.clear()
    p.at += STALE_S + 5
    assert p.show("3-2", hp=64).lines == []


def test_only_the_chatty_one_fills_the_silence(topics):
    assert "idle" in Play("chatty").show("3-1", 20, 6, 80, seconds=100).lines
    assert Play("normal").show("3-1", 20, 6, 80, seconds=300).lines == ["late"]


# ---------------------------------------------------------------------- 高手博弈提醒
def test_coach_breaks_streak_and_losing(topics):
    p = Play("normal")
    for stage in ("2-1", "2-2", "2-3", "2-4", "2-5", "2-6", "2-7"):
        p.show(stage, 20, 4, 100)
    p.show("3-1", 20, 5, 100, seconds=5).show("3-1", 20, 5, 92)  # 4 连胜在 3-1 被终结
    assert any(x.startswith("broke_streak n=4") for x in p.lines)

    q = Play("normal").show("2-1", 10, 3, 100).show("2-2", 14, 3, 95).show("2-3", 18, 3, 89).show("2-5", 24, 4, 82)
    q.show("2-6", 30, 4, 82).show("2-7", 36, 4, 82)  # 3 连败刚断
    assert any(x.startswith("broke_losing n=3") for x in q.lines)


def test_coach_warns_yoyo_and_greedy_gold(topics):
    # 一胜一负连续 4 场坐过山车（2-2 输、2-3 赢、2-5 输、2-6 赢）
    p = Play("normal").show("2-1", 12, 4, 100).show("2-2", 16, 4, 94)
    p.show("2-3", 20, 4, 94).show("2-4", 20, 4, 94).show("2-5", 24, 5, 88)
    p.show("2-6", 28, 5, 88).show("2-7", 32, 5, 88)
    assert any(x.startswith("yo_yo") for x in p.lines)

    # 手握 50+ 金币且低血仍吃重伤：紧急贪息止血提醒（weight=3）
    g = Play("quiet").show("4-1", 56, 7, 62).show("4-2", 56, 7, 50)
    assert any(s.text.startswith("greedy_gold") and s.weight == 3 for s in g.said)


def test_coach_utility_check_near_interest_and_augment_balance(topics):
    # 3-7 野怪回合提醒进 4 阶段前补齐团队破抗与重伤
    p = Play("normal").show("3-6", 30, 6, 80).show("3-7", 34, 6, 80)
    assert "utility_check" in p.lines

    # 卡 28/29 块利息（话多模式提醒）
    c = Play("chatty").show("2-3", 20, 4, 100).show("2-3", 29, 4, 100)
    assert "near_interest" in c.lines

    # 海克斯经济/战力配平检测
    a = Play("normal").show("3-2", 30, 6, 80)
    say_econ = a.chatter.see_augments(("gold", "gold"), a.at + 30)
    assert say_econ is not None and say_econ.text == "econ_heavy n=2" and say_econ.weight == 3

    b = Play("normal").show("3-2", 30, 6, 80)
    say_bal = b.chatter.see_augments(("gold", "fight"), b.at + 30)
    assert say_bal is not None and say_bal.text == "aug_balanced" and say_bal.weight == 2
