"""路飞桌宠什么时候开口、说哪一句（云顶之弈高手提醒引擎）。只有规则，不碰 Qt。

围绕出装乘区/功能闭环、站位博弈、经济节奏（血量与利息、断连胜连败、一胜一负、贪息止血、D 牌期望）
以及海克斯经济战力配平生成精炼提醒；返回带权重 ``weight`` 的 ``Say`` 供气泡与离线语音分级播报。
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass, field
from string import Formatter

from grandmaster.data.tft.journal import SOLO, Game, Round, stage_order
from grandmaster.engine.tft.pet_lines import TOPICS

STILL_S = 1.2  # 血量、等级停下来这么久才说
STILL_GOLD_S = 2.5  # 花钱是一下一下点的，多等一会儿
SURE_S = 3.0  # 换了回合再等这么久还没掉血，才说上一场没掉血：血有时晚一点才掉
STALE_S = 8.0  # 过了这么久还没轮到说的（例如中间在选海克斯），就不再提了
SMALL_HIT, BIG_HIT = 4, 15  # 掉这么多以内算擦破皮，这么多以上算重的
GREEDY_GOLD, GREEDY_HP, GREEDY_HIT = 50, 55, 10  # 手握 50 块且血量偏低仍吃重伤：提醒别死憋利息
LOW = ((10, "below_10"), (20, "below_20"), (40, "below_40"))  # 第一次掉到这么多以下
MARKS = (3, 5, 7, 10)  # 连着几场才值得说
RICH, POOR = 50, 20  # 存到这么多说一次，花到这么少以后再存满才说第二次
BIG_SPEND = 30  # 一个回合花了这么多
IDLE_S = 75  # 这么久没说话，「话多」时自己找话说
JUST_NOW_S = 12 * 60  # 上一局是这么久以内打完的才提：再早的话中间可能还打过别的，只是还没记到


@dataclass(frozen=True)
class Talk:
    """话多少。"""

    need: int  # 多要紧的才说，见 pet_lines.Topic
    gap: float  # 两句之间至少隔几秒
    most: int  # 一个回合最多几句


TALKS = {"quiet": Talk(3, 45, 1), "normal": Talk(2, 20, 1), "chatty": Talk(1, 8, 3)}


@dataclass(frozen=True)
class Say:
    mood: str  # normal | happy | hurt | wow
    text: str  # 空的：只换个表情
    weight: int = 2  # 3 紧急提醒 | 2 关键节奏 | 1 话多补充


@dataclass
class _News:
    topic: str
    due: float  # 到这时候还没变才说
    facts: dict[str, int | str] = field(default_factory=dict)


@dataclass
class _Match:
    """一局里记着的事。"""

    began: float
    whole: bool  # 是从开局看起的
    stage: str
    news: dict[str, _News]  # 等着说的，同一类只留最新的一件
    hp: int | None = None
    hp_before: int | None = None  # 这个回合开始以前的血量
    unhurt: int | None = None  # 上一场要是没掉血，现在应该还是这么多
    hurt_in: str = ""  # 最近一次是在哪个回合掉的血
    kept: int = 0  # 连着几场没掉血
    losing: int = 0  # 连着几场掉血
    outcomes: list[str] = field(default_factory=list)  # 最近真实对局胜负序列 "W"/"L"
    yoyo_at: int = -4  # 上次提醒一胜一负时已打了多少场
    level: int | None = None
    gold: int | None = None
    tier: int = 0  # 最多存到过几个 10 块
    rich: bool = False
    spent_in: str = ""  # 在哪个回合说过花钱了
    near_in: str = ""  # 在哪个回合提醒过卡利息
    utility_done: bool = False  # 3-5 / 4-1 团队破抗重伤提醒是否已说
    greedy_in: str = ""  # 上次提醒贪息止血的阶段
    aug_seen: int = 0  # 已点评过前几个海克斯
    tens: int = 0  # 说过第几个十分钟
    spoke: float = -math.inf
    lines: int = 0  # 这个回合说了几句


def fights(stage: str) -> bool:
    """这个回合是和别的玩家打。第一阶段是野怪，后面每个阶段第 4 个回合选秀、第 7 个回合打野怪。"""
    a, b = stage_order(stage)
    return a >= 2 and b not in (4, 7)


def last_place(games: Sequence[Game], began: float) -> int | None:
    """刚打完的上一局第几名。拿不准是不是上一局的就不提。games 新的在前。"""
    game = games[0] if games else None
    return game.place if game and game.queue in SOLO and 0 <= began - game.end <= JUST_NOW_S else None


def needs(line: str) -> set[str]:
    """这句台词要用到哪几个数字。"""
    return {name for _, name, _, _ in Formatter().parse(line) if name}


class Chatter:
    def __init__(self, talk: str = "normal", rng: random.Random | None = None) -> None:
        self.talk = talk  # quiet | normal | chatty，可以随时换；写错了当成 normal
        self._rng = rng or random.Random()
        self._match: _Match | None = None
        self._now: Round | None = None
        self._used: dict[str, list[str]] = {}  # 每种话说过哪几句，都说过一遍才从头来

    def see(self, began: float, now: Round, at: float, last: int | None = None) -> Say | None:
        """看到了一次。began：这一局的编号；last：上一局第几名。有话说或者要换表情时返回。"""
        m, self._now = self._match, now
        if m is None or m.began != began:
            m = self._match = _meet(began, now, at, last)
        elif now.stage != m.stage:
            _turn(m, now, at)
        _blood(m, now.hp, at)
        _grow(m, now.level, at)
        _money(m, now, at)
        return self.speak(at)

    def see_augments(self, groups: Sequence[str], at: float) -> Say | None:
        """结合本局已选海克斯的分组（gold 经济 / fight 战力等），点评经济与战力配平。"""
        m, now = self._match, self._now
        if m is None or now is None or len(groups) < 2 or len(groups) <= m.aug_seen:
            return None
        m.aug_seen = len(groups)
        econ = sum(1 for g in groups if g == "gold")
        fight = sum(1 for g in groups if g in ("fight", "gear"))
        if econ >= 2:
            m.news["aug"] = _News("econ_heavy", at, {"n": econ})
        elif fight >= 1 and len(groups) == 2:
            m.news["aug"] = _News("aug_balanced", at)
        return self.speak(at)

    def speak(self, at: float) -> Say | None:
        """到时候该说的。这一眼没读到数字也要来问一次，不然刚出局、画面变了的那句就说不出来。"""
        m, now = self._match, self._now
        if m is None or now is None:
            return None
        ready = {key: n for key, n in m.news.items() if n.due <= at}
        for key in ready:  # 同时有几件就只说最要紧的，别的过去就过去了
            del m.news[key]
        fresh = [n for n in ready.values() if at - n.due <= STALE_S]
        if fresh:
            return self._say(m, max(fresh, key=lambda n: TOPICS[n.topic].weight), now, at)
        bored = at - m.spoke >= IDLE_S and self._limits.need <= TOPICS["idle"].weight
        return self._say(m, _News("idle", at), now, at) if bored else None

    @property
    def _limits(self) -> Talk:
        return TALKS.get(self.talk, TALKS["normal"])

    def tell(self, topic: str, facts: dict[str, int | str]) -> Say:
        """直接说一句这种话，不管多久没说了。给「放出来看看」用。"""
        t = TOPICS[topic]
        return Say(t.mood, self._line(topic, facts), t.weight)

    def _say(self, m: _Match, news: _News, now: Round, at: float) -> Say | None:
        topic, talk = TOPICS[news.topic], self._limits
        waits = at - m.spoke < talk.gap or m.lines >= talk.most
        text = ""
        if topic.weight >= talk.need and (topic.weight >= 3 or not waits):
            always = {"stage": now.stage, "hp": now.hp, "gold": now.gold, "level": now.level}
            text = self._line(news.topic, {k: v for k, v in {**always, **news.facts}.items() if v is not None})
        if text:
            m.spoke = at
            m.lines += topic.weight < 3  # 紧急提醒不占平时一回合一句的名额
        return Say(topic.mood, text, topic.weight) if text or topic.mood != "normal" else None

    def _line(self, topic: str, facts: dict[str, int | str]) -> str:
        """挑一句没说过的。要用的数字没读到的不挑。"""
        fits = [line for line in TOPICS[topic].lines if needs(line) <= facts.keys()]
        used = self._used.setdefault(topic, [])
        if not set(fits) - set(used):
            del used[:-1]  # 从头来，刚说过的那句还是先不说
        fresh = [line for line in fits if line not in used] or fits
        if not fresh:
            return ""
        line = self._rng.choice(fresh)
        used.append(line)
        return line.format(**facts)


# ---------------------------------------------------------------------- 发生了什么
def _meet(began: float, now: Round, at: float, last: int | None) -> _Match:
    whole = stage_order(now.stage) < (2, 1)
    if not whole:
        topic = "late"
    elif last is None:
        topic = "start"
    else:
        topic = "after_win" if last == 1 else "after_top4" if last <= 4 else "after_low"
    return _Match(began, whole, now.stage, {"meet": _News(topic, at, {} if last is None else {"place": last})})


def _turn(m: _Match, now: Round, at: float) -> None:
    """换了回合。"""
    before, m.stage, m.lines = m.stage, now.stage, 0
    m.unhurt = m.hp_before if fights(before) and m.hurt_in != before else None
    m.hp_before = m.hp
    (was, step), (stage, cur_step) = stage_order(before), stage_order(now.stage)
    if (was, stage) == (1, 2):
        m.news["round"] = _News("creeps", at)
    elif not m.utility_done and stage == 3 and cur_step == 7:
        m.utility_done = True
        m.news["round"] = _News("utility_check", at)
    elif stage > was:
        m.news["round"] = _News("late_stage" if stage >= 5 else "stage", at, {"n": stage})
    elif step == 4:
        m.news["round"] = _News("carousel", at)
    tens = int((at - m.began) // 600)
    if m.whole and tens > m.tens and tens >= 2:
        m.news["minutes"] = _News("minutes", at, {"n": tens * 10})
    m.tens = max(m.tens, tens)


def _record_outcome(m: _Match, result: str) -> bool:
    """记录最近真实打架胜负，判断是否陷入最亏经济的一胜一负坐过山车（连续 4 场交替）。"""
    m.outcomes.append(result)
    if len(m.outcomes) > 8:
        del m.outcomes[:-8]
    if len(m.outcomes) >= 4 and len(m.outcomes) - m.yoyo_at >= 4:
        tail = "".join(m.outcomes[-4:])
        if tail in ("WLWL", "LWLW"):
            m.yoyo_at = len(m.outcomes)
            return True
    return False


def _blood(m: _Match, hp: int | None, at: float) -> None:
    if hp is None:
        return
    unhurt, m.unhurt = m.unhurt, None
    if unhurt is not None and hp == unhurt:
        was_losing = m.losing
        m.kept, m.losing = m.kept + 1, 0
        yoyo = _record_outcome(m, "W")
        if was_losing >= 3:
            m.news["fight"] = _News("broke_losing", at + SURE_S, {"n": was_losing, "hp": hp})
        elif yoyo:
            m.news["fight"] = _News("yo_yo", at + SURE_S, {"hp": hp})
        else:
            m.news["fight"] = _News("streak" if m.kept in MARKS else "kept", at + SURE_S, {"n": m.kept, "hp": hp})
    was, m.hp = m.hp, hp
    if was is None or hp == was:
        return
    if hp > was:
        m.news["hp"] = _News("healed", at + STILL_S, {"n": hp - was, "hp": hp})
        return
    m.news.pop("fight", None)
    was_kept = m.kept
    m.kept = 0
    yoyo = False
    if m.hurt_in != m.stage:
        m.hurt_in, m.losing = m.stage, m.losing + 1
        if fights(m.stage):
            yoyo = _record_outcome(m, "L")
    waiting = m.news.get("hp")
    top = int(waiting.facts.get("was", was)) if waiting else was  # 血还在往下掉，从最开始的算
    lost = top - hp
    topic = _hit(m, top, hp, m.losing, was_kept, yoyo)
    facts: dict[str, int | str] = {"lost": lost, "was": top, "hp": hp, "n": was_kept if topic == "broke_streak" else m.losing}
    m.news["hp"] = _News(topic, at + STILL_S, facts)


def _hit(m: _Match, was: int, hp: int, losing: int, was_kept: int, yoyo: bool) -> str:
    if hp <= 0:
        return "out"
    for line, topic in LOW:
        if hp <= line < was:
            return topic
    lost = was - hp
    stage_no = str(stage_order(m.stage)[0])
    if (m.gold or 0) >= GREEDY_GOLD and hp <= GREEDY_HP and lost >= GREEDY_HIT and m.greedy_in != stage_no:
        m.greedy_in = stage_no
        return "greedy_gold"
    if was_kept >= 3:
        return "broke_streak"
    if yoyo:
        return "yo_yo"
    if losing in MARKS:
        return "losing"
    return "small_hit" if lost <= SMALL_HIT else "big_hit" if lost >= BIG_HIT else "hit"


def _grow(m: _Match, level: int | None, at: float) -> None:
    if level is None:
        return
    was, m.level = m.level, level
    if was is not None and level > was:
        topic = "high_level" if level >= 9 else "level" if level >= 6 else "small_level"
        m.news["level"] = _News(topic, at + STILL_S, {"level": level})


def _money(m: _Match, now: Round, at: float) -> None:
    gold = now.gold
    if gold is None or gold == m.gold:
        return
    first, m.gold = m.gold is None, gold
    tier, before = min(gold, RICH) // 10, m.tier
    m.tier = max(m.tier, tier)
    if first:  # 刚看到的时候就有这么多，不算刚存到的
        m.rich = gold >= RICH
        return
    waiting = m.news.pop("gold", None)  # 还没说出口的，按现在的数重新算
    if waiting is not None and waiting.topic == "rich" or gold < POOR:
        m.rich = False
    if gold >= RICH and not m.rich:
        m.rich = True
        m.news["gold"] = _News("rich", at + STILL_GOLD_S, {"gold": gold})
    elif gold < RICH and (tier > before or waiting is not None and tier == before):
        m.news["gold"] = _News("saved", at + STILL_GOLD_S, {"gold": gold})
    elif 18 <= gold <= 49 and gold % 10 in (8, 9) and m.near_in != m.stage:
        m.near_in = m.stage
        m.news["gold"] = _News("near_interest", at + STILL_GOLD_S, {"gold": gold})
    peak = now.peak or gold
    if m.spent_in != m.stage or "spent" in m.news:  # 还没说出口的，跟着接着花的改
        topic = "spent" if peak - gold >= BIG_SPEND else "broke" if gold == 0 and peak >= 10 else ""
        if topic:
            m.spent_in = m.stage
            m.news["spent"] = _News(topic, at + STILL_GOLD_S, {"spent": peak - gold, "peak": peak, "gold": gold})
