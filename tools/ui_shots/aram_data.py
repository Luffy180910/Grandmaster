"""大乱斗截图用的：编的对局、选人、战绩。各种情况都有，名字最长的英雄和海克斯也在里面。"""

from __future__ import annotations

import random
import time

from grandmaster.data.aram import Dataset
from grandmaster.data.aram.my_games import MyGame
from grandmaster.data.aram.players import Played
from grandmaster.data.aram.post_game import Battle, Fighter
from grandmaster.game.lcu import ChampSelectState, Seat, SwapReply
from grandmaster.services.aram import bench as bt
from grandmaster.services.aram.players import DONE, FAILED, PRIVATE, READING, Found


def longest_champion(ds: Dataset):
    return max(ds.champions.values(), key=lambda c: len(c.name))


def battle(ds: Dataset) -> Battle:
    """一局打完的：有人 C、有人坑、有人挂机，名字最长的英雄也在里面。"""
    dealer, front, helper = (3031, 3036, 3094), (3068, 3065, 3075), (6617, 3504, 6616)
    rows = (  # 英雄、我方、杀死助、伤害、承伤、减免、治疗、控制、出装
        ("金克丝", True, (24, 7, 15), 61200, 24100, 11800, 5200, 21, dealer),
        ("赛恩", True, (9, 9, 28), 33800, 78100, 96400, 21900, 61, front),
        ("亚索", True, (11, 10, 15), 30900, 38200, 27100, 9800, 34, dealer),
        ("娜美", True, (2, 6, 38), 14100, 21900, 8800, 46200, 52, helper),
        (longest_champion(ds).name, True, (3, 12, 21), 19800, 29800, 12100, 3100, 44, dealer),
        ("艾克", False, (19, 8, 17), 58700, 47900, 41200, 30100, 30, dealer),
        ("蒙多医生", False, (8, 10, 22), 34200, 82300, 88700, 61900, 12, front),
        ("维迦", False, (11, 9, 20), 36900, 22700, 9100, 2400, 41, dealer),
        ("薇恩", False, (5, 14, 16), 25900, 27100, 11900, 7700, 6, dealer),
        ("凯南", False, (1, 8, 6), 6100, 14800, 7300, 900, 9, dealer))
    return Battle(1, True, tuple(
        Fighter(ds.champion_by_name(name).id, ally, name == "亚索", *kda, *numbers, items, penta=name == "艾克", away=name == "凯南")
        for name, ally, kda, *numbers, items in rows))


def swaps(bench: bt.Bench, ds: Dataset) -> None:
    """一局选人：替补席上有好几个英雄，点过几次，各种结果都有。"""
    longest = longest_champion(ds).id
    a, b, c, *others = (ds.champion_by_name(name).id for name in ("墨菲特", "亚索", "金克丝", "拉克丝", "锤石", "盖伦"))
    now, ok = time.monotonic(), SwapReply(True, 204)
    refused = SwapReply(True, 500, "Champion is on cooldown and cannot be swapped from the bench right now")
    bench.session = ChampSelectState(0, c, (), (a, longest, b, *others), True, 0)
    bench._seen = {a: now - 1.2, longest: now - 0.3, b: now - 60}
    bench.tries = [
        bt.Try(longest, "20:05:31", 2.8, now, 1, now, ok),
        bt.Try(c, "20:05:26", 2.6, now, 1, now, ok, bt.LANDED, 0.06),
        bt.Try(b, "20:05:22", 0.0, now, 1, now, ok, bt.LANDED, 0.05),
        bt.Try(a, "20:05:20", 0.0, now, 2, now, ok, bt.CANCELLED),
        bt.Try(longest, "20:05:12", 3.0, now, 20, now, refused, bt.TOO_LATE),
        bt.Try(b, "20:05:03", 3.0, now, 21, now, ok, bt.TOO_LATE),
        bt.Try(a, "20:04:51", 0.0, now, 9, now, ok, bt.GONE),
        bt.Try(a, "20:04:40", 0.0, now, 1, now, SwapReply(False, message="ConnectionError"), bt.OFFLINE)]


def my_games(ds: Dataset, n: int = 96) -> list[MyGame]:
    """自己的战绩：常玩十几个英雄，每局四个海克斯，胜负随便给。"""
    dice = random.Random(7)
    heroes = sorted(ds.champions, key=lambda c: -ds.champions[c].games)[:18]
    longest = max(ds.augments.values(), key=lambda a: len(a.name)).id
    pool = [longest, *dice.sample(sorted(ds.augments), 40)]
    return [MyGame(str(i), float(i), dice.choices(heroes, range(18, 0, -1))[0],
                   tuple(dict.fromkeys(dice.choices(pool, range(41, 0, -1), k=4))), dice.random() < 0.55)
            for i in range(1, n + 1)]


def players(ds: Dataset) -> tuple[tuple[Seat, ...], dict[str, Found]]:
    """一局的队友和对手：各种情况都有，名字有长有短。"""
    dice = random.Random(11)
    heroes = [longest_champion(ds).id, *dice.sample(sorted(ds.champions), 8)]
    names = ["今晚一定早睡", "雪人别冲了我害怕冲不动了", "小明", "嚎哭深渊老住户", "冰雪节摸鱼冠军", "上单教父", "路人甲", "", "丢雪球的"]
    states = [DONE, DONE, PRIVATE, DONE, DONE, DONE, FAILED, READING, DONE]
    seats, found = [], {}
    for i, (hero, name, state) in enumerate(zip(heroes, names, states)):
        games = tuple(Played(dice.choice((hero, *heroes)), dice.random() < 0.52, dice.randint(2, 28), dice.randint(3, 18),
                             dice.randint(8, 48), i != 3 and dice.random() < 0.8) for _ in range(20)) if state == DONE else ()
        found[f"p{i}"] = Found(state, name, games)
        seats.append(Seat(f"p{i}", hero, i < 4))
    seats[7] = Seat("", heroes[7], False, True)
    return tuple(seats), found
