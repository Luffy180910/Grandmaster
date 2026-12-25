"""自己的云顶对局排成表：一局一行。「数据」页和导出的文件用同一份。

页面上只放最要紧的几列，导出的是全部：一局一行的一张，每个回合一行的一张。
只有自己的数据：同一局里别人的，读战绩时就去掉了（``data/tft/journal.py`` 的 ``own_rows``）。
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping, Sequence

from grandmaster.data.tft.details import NOTHING, Details, TraitUse, round_name
from grandmaster.data.tft.journal import QUEUES, Game, Offer, Round, stage_order
from grandmaster.data.tft.model import Catalog
from grandmaster.engine.tft.review import Review

Sheet = list[list[Any]]  # 第一行是列名

RANKED, NORMAL = 1100, 1090
KINDS = {"all": "全部", "ranked": "排位", "normal": "匹配", "other": "其他模式"}
LEADS = 2  # 没对上哪套阵容时，写装备最多的几个弈子
AUGMENT_STAGES = ("2-1", "3-2", "4-2")  # 选海克斯的回合。导出时没记到也留着列，每次导出的列才一样


@dataclass(frozen=True)
class Placed:
    """最后盘面上的一个弈子，都是写给人看的名字。资料里没有的写编号，不丢掉。"""

    name: str
    cost: int  # 不认识的是 0
    star: int
    items: tuple[str, ...]


@dataclass(frozen=True)
class Chosen:
    """一次选海克斯。"""

    stage: str  # 「3-2」，没读出来时为空
    picked: str  # 不知道选了哪张时为空
    given: tuple[str, ...]  # 给过的全部，刷新掉的也算；没认出来的不列
    guessed: bool  # 选了哪张是按鼠标位置猜的，自己没有点过


@dataclass(frozen=True)
class Row:
    game: Game
    details: Details  # 没读到的项是 None
    comp: str  # 打的是统计里的哪套阵容，没对上的为空
    board: tuple[Placed, ...]  # 装备多的、贵的在前
    traits: tuple[str, ...] | None  # 「K/DA 3」，档次高的在前；没读到是 None
    chosen: tuple[Chosen, ...]
    rounds: tuple[Round, ...]

    @property
    def leads(self) -> str:
        """装备最多的几个弈子。没对上阵容时看它大概知道打的是什么。"""
        return "、".join(p.name for p in self.board[:LEADS] if p.items)

    @property
    def level(self) -> int | None:
        return self.game.level or None

    @property
    def when(self) -> str:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(self.game.end))

    @property
    def last_stage(self) -> str:
        """打到几之几，没读到时为空。"""
        return round_name(self.details.last_round) if self.details.last_round else ""


def queue_name(queue: int) -> str:
    return QUEUES.get(queue, "其他")


def build(reviews: Iterable[Review], details: Mapping[str, Details], catalog: Catalog) -> list[Row]:
    """顺序和 reviews 一样，新的在前。"""
    out = []
    for r in reviews:
        more = details.get(r.game.id, NOTHING)
        out.append(Row(r.game, more, r.comp.name if r.comp else "", _board(r.game, catalog),
                       None if more.traits is None else _traits(more.traits, catalog),
                       tuple(_chosen(o, catalog) for o in r.offers), r.rounds))
    return out


def _board(game: Game, catalog: Catalog) -> tuple[Placed, ...]:
    out = []
    for p in game.pieces:
        unit = catalog.unit(p.unit)
        items = tuple(item.name if (item := catalog.item(i)) else i for i in p.items)
        out.append(Placed(unit.name if unit else p.unit, unit.cost if unit else 0, p.star, items))
    return tuple(sorted(out, key=lambda p: (-len(p.items), -p.cost, -p.star)))


def _traits(uses: Iterable[TraitUse], catalog: Catalog) -> tuple[str, ...]:
    found = []
    for use in uses:
        trait = catalog.trait(use.trait)
        style = trait.levels[use.tier - 1].style if trait and use.tier <= len(trait.levels) else 0
        found.append((-style, -use.units, f"{trait.name if trait else use.trait} {use.units}"))
    return tuple(text for *_, text in sorted(found))


def _chosen(offer: Offer, catalog: Catalog) -> Chosen:
    def name(augment: str) -> str:
        found = catalog.augment(augment)
        return found.name if found else augment

    given = tuple(name(a) for a in (*offer.choices, *offer.rerolled) if a)
    return Chosen(offer.stage, name(offer.picked) if offer.picked else "", given, bool(offer.picked) and not offer.confirmed)


# ---------------------------------------------------------------------- 筛选和排序
def of_kind(rows: Sequence[Row], kind: str) -> list[Row]:
    """kind 是 KINDS 里的编号。"""
    queue = {"ranked": RANKED, "normal": NORMAL}.get(kind)
    if queue is not None:
        return [r for r in rows if r.game.queue == queue]
    return [r for r in rows if kind == "all" or r.game.queue not in (RANKED, NORMAL)]


SORTS: dict[str, Callable[[Row], Any]] = {
    "time": lambda r: r.game.end,
    "queue": lambda r: queue_name(r.game.queue),
    "place": lambda r: r.game.place,
    "level": lambda r: r.level,
    "comp": lambda r: r.comp or None,
    "damage": lambda r: r.details.damage,
    "eliminated": lambda r: r.details.eliminated,
    "gold": lambda r: r.details.gold,
    "round": lambda r: r.details.last_round,
}


def sort_rows(rows: Sequence[Row], key: str, descending: bool) -> list[Row]:
    """一样的，新的在前。没有数的不管怎么排都在最后，不然从小到大时前几页全是空的。"""
    value = SORTS[key]
    newest = sorted(rows, key=lambda r: -r.game.end)
    known = [r for r in newest if value(r) is not None]
    return sorted(known, key=value, reverse=descending) + [r for r in newest if value(r) is None]


# ---------------------------------------------------------------------- 导出的两张表
# 回合写成「阶段」「回合」两列数字：写成「3-2」的话，Excel 打开时会自己改成 3 月 2 日
def game_sheet(rows: Sequence[Row]) -> Sheet:
    """一局一行，记到的全都在。没记到的空着。"""
    seen = {c.stage for r in rows for c in r.chosen}
    stages = sorted({*AUGMENT_STAGES, *seen} - {""}, key=stage_order) + [""] * ("" in seen)
    head = ["对局编号", "结束时间", "赛季", "游戏版本", "模式", "名次", "等级", "阵容", "对玩家伤害", "淘汰人数", "剩余金币",
            "结束阶段", "结束回合", "存活分钟", "羁绊", "弈子和装备"]
    for stage in stages:
        where = stage or "没读出回合的"
        head += [f"{where} 海克斯", f"{where} 给过的"]
    return [[*head, "海克斯有几个是猜的"], *(_game_cells(r, stages) for r in rows)]


def _game_cells(r: Row, stages: Sequence[str]) -> list[Any]:
    g, d = r.game, r.details
    ended = stage_order(r.last_stage) if r.last_stage else (None, None)
    cells = [g.id, r.when, g.set_no or None, d.version, QUEUES.get(g.queue) or f"其他 {g.queue}", g.place, r.level, r.comp, d.damage,
             d.eliminated, d.gold, *ended, None if d.alive is None else round(d.alive / 60, 1),
             None if r.traits is None else "、".join(r.traits), "；".join(_piece_text(p) for p in r.board)]
    for stage in stages:
        here = [c for c in r.chosen if c.stage == stage]
        cells += ["、".join(c.picked for c in here if c.picked), "、".join(name for c in here for name in c.given)]
    return [*cells, sum(c.guessed for c in r.chosen) if r.chosen else None]


def _piece_text(p: Placed) -> str:
    return f"{p.name} {p.star} 星" + (f"（{'、'.join(p.items)}）" if p.items else "")


def round_sheet(rows: Sequence[Row]) -> Sheet:
    """每个回合一行。用对局编号和上一张表对得起来。"""
    out: Sheet = [["对局编号", "结束时间", "名次", "阶段", "回合", "回合结束时金币", "这回合最多金币", "等级", "血量"]]
    for r in rows:
        out += [[r.game.id, r.when, r.game.place, *stage_order(x.stage), x.gold, x.peak, x.level, x.hp] for x in r.rounds]
    return out
