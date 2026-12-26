"""从云顶客户端读自己的战绩。

客户端一次给一页。平时翻到上次记到的那一局就停，所以多数时候只要一页；第一次用、隔了很久没开程序时接着往前翻，
中间的才不会漏。玩家点「重新读战绩」时不管上次记到哪，都翻到这个赛季开头。

以前赛季的只留最近那一页里带着的：资料里只有这个赛季的名字，再往前翻来的只能显示编号。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from grandmaster.data.tft.details import Details, parse_details
from grandmaster.data.tft.journal import MAX_GAMES, SOLO, Game, history_rows, parse_history

PAGE = 20  # 不写要几局时，客户端给的也是这么多
MAX_PAGES = MAX_GAMES // PAGE  # 再多也存不下


@dataclass(frozen=True)
class Found:
    games: list[Game]  # 新的在前
    details: dict[str, Details]
    cut: bool = False  # 翻到一半客户端没回应，更早的还没读到


def read_history(lcu, last: float = 0.0, cleared: float = 0.0, everything: bool = False,
                 go_on: Callable[[], bool] = lambda: True) -> Found | None:
    """没登录、客户端没给战绩时返回 None。

    lcu 是连着云顶客户端的 :class:`~grandmaster.game.lcu.LcuClient`。last 是记过的最近一局什么时候打完的，翻到它就够了
    （看时间不看编号：换了一个号登录时一局都对不上，不能因此翻完那个号的整个赛季）；cleared 是清空记录的时间，这以前的不要；
    everything 是玩家自己点的，这两样都不管。go_on 每翻一页问一次，程序要关了就不再翻。
    """
    games: dict[str, Game] = {}
    details: dict[str, Details] = {}
    me, begin, season, cut = "", 0, 0, False
    for page in range(MAX_PAGES):
        try:
            got = lcu.my_tft_matches(begin)
        except Exception:  # noqa: BLE001  太久没回应：第一页就这样算没读到，后面的只是更早的没读完
            if not page:
                raise
            cut = True
            break
        if got is None or page and got[0] != me:  # 翻到头了，或者中途换了账号
            break
        me, payload = got
        fresh = [g for g in parse_history(payload, me) if g.id not in games]
        season = season or next((g.set_no for g in fresh if g.queue in SOLO), 0)
        # 只看匹配和排位：临时的怀旧模式用的是很早的赛季编号，不是翻到头了
        older = next((i for i, g in enumerate(fresh) if g.queue in SOLO and 0 < g.set_no < season), None)
        games |= {g.id: g for g in (fresh[:older] if page else fresh)}
        details |= parse_details(payload, me)
        met = any(g.end <= max(last, cleared) for g in fresh)
        # 一局新的都没有：有的客户端不管要第几页，给的都是同一页
        if not fresh or older is not None or met and not everything or not go_on():
            break
        begin += len(history_rows(payload))
    if not me:
        return None
    return Found([g for g in games.values() if everything or g.end > cleared], details, cut)
