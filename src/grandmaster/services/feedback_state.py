"""记问题时把当时的状态写成一份能存的数据，以及平时往运行日志里写发生了什么。

别人的名字、编号和战绩一样都不写：这里一项一项挑着拿，不要改成把整个对象倒出来，
``ClientSnapshot.seats``、``PlayerRow``、``Fighter`` 里都有别人的东西。
"""

from __future__ import annotations

import platform
import traceback
from dataclasses import asdict
from typing import Any, Callable

from grandmaster.game.mode import MODE_LABELS, TFT
from grandmaster.services.models import PHASE_LABELS, ClientSnapshot, SelectionView
from grandmaster.system.elevation import is_admin
from grandmaster.system.log import log
from grandmaster.version import app_version

PERSONAL = ("nickname", "motto", "avatar_path", "homepage", "fan_group", "chat_lines")  # 和问题没关系的设置


def where(snap: ClientSnapshot) -> str:
    """当时在哪里，写在列表里：「大乱斗游戏中」。"""
    if snap.tft_open and snap.mode == TFT and not snap.in_game:
        return "开着云顶"
    if snap.phase in (None, "None"):
        return "游戏中" if snap.in_game else "没在打"
    return MODE_LABELS.get(snap.mode or "", "") + PHASE_LABELS.get(snap.phase, snap.phase)


# ---------------------------------------------------------------------- 当时的状态
def describe(c) -> dict:
    """c 是 Controller。哪一段拿不到就写上原因，别的照记：出问题的可能正是那一段。"""
    parts: dict[str, Callable[[], Any]] = {
        "app": lambda: {"version": app_version(), "admin": is_admin(), "system": platform.platform()},
        "client": lambda: _client(c.snapshot),
        "aram": lambda: _aram(c),
        "scan": lambda: _scan(c.scan),
        "chat": lambda: {"last": c.chat.last, "note": c.chat.note, "where": c.chat.where},
        "tft": lambda: _tft(c),
        "updates": lambda: c.updates.diagnostics().splitlines(),
        "settings": lambda: {k: v for k, v in asdict(c.settings).items() if k not in PERSONAL},
    }
    out = {}
    for name, read in parts.items():
        try:
            out[name] = read()
        except Exception:  # noqa: BLE001
            out[name] = {"error": traceback.format_exc(limit=4)}
    return out


def _client(snap: ClientSnapshot) -> dict:
    return {
        "connected": snap.lcu_connected, "message": snap.lcu_message, "phase": snap.phase, "queue": snap.queue_id, "mode": snap.mode,
        "in_game": snap.in_game, "game_id": snap.game_id, "tft_open": snap.tft_open,
        "champ_select": asdict(snap.champ_select) if snap.champ_select else None,
        "live": asdict(snap.live) if snap.live else None,
        "seats": [{"champion": s.champion, "ally": s.ally, "hidden": s.hidden, "known": bool(s.puuid)} for s in snap.seats],
        "owned_champions": len(snap.owned_champions) if snap.owned_champions is not None else None,
    }


def _aram(c) -> dict:
    ds = c.dataset
    return {
        "data": asdict(ds.meta) if ds is not None else None, "band": c.settings.band,
        "champion": c.champion_id, "champion_name": ds.champion_name(c.champion_id) if ds and c.champion_id else "",
        "owned_augments": list(c.owned_augments),
        "selection": _selection(c.selection), "history": [_selection(v) for v in c.history],
        "record": {"games": len(c.record.games), "status": c.record.status},
        "players": {"rows": [{"champion": r.champion, "state": r.state} for ally in (True, False) for r in c.players.rows(ally)],
                    "problem": c.players.problem},
        "post_game": {"state": c.post_game.state, "problem": c.post_game.problem, "grades": _grades(c.post_game.review)},
        "bench": [{"champion": t.champion, "clock": t.clock, "cooling": round(t.cooling, 2), "times": t.times, "end": t.end,
                   "took": round(t.took, 2), "reply": asdict(t.reply) if t.reply else None} for t in c.bench.tries],
    }


def _selection(view: SelectionView | None) -> dict | None:
    if view is None:
        return None
    return {
        "at": view.timestamp, "window": asdict(view.window) if view.window else None, "missing": view.missing,
        "round": view.advice.round_no, "best": view.advice.best_index, "summary": view.advice.summary,
        "cards": [{"id": c.augment_id, "name": c.name, "score": round(c.score), "text": c.text} for c in view.cards],
    }


def _grades(review) -> list[dict]:
    if review is None:
        return []
    return [{"champion": g.fighter.champion, "ally": g.fighter.ally, "score": round(g.score, 1), "mark": g.mark} for g in review.grades]


def _scan(scan) -> dict:
    out: dict = {"mode": scan.mode(), "ready": scan.scanner is not None, "ocr": scan.diagnostics(), "last": None}
    r = scan.latest
    if r is not None:
        out["last"] = {
            "window": asdict(r.window), "ms": round(r.elapsed_ms), "reads": r.reads,
            "layout": asdict(r.layout) if r.layout is not None else None,
            "slots": [{"visible": s.visible, "card": s.card.name if s.card else None, "texts": list(s.texts)} for s in r.slots],
        }
    return out


def _tft(c) -> dict:
    now = c.journal.rounds.current
    return {
        "recorder": c.journal.status, "data_problem": c.tft.problem, "rank": c.tft.rank,
        "set": c.tft.catalog.set_no if c.tft.catalog else None,
        "games": len(c.journal.journal.games), "round": asdict(now[1]) if now else None,
        "tracks": [asdict(t) for t in c.journal.journal.tracks[-2:]], "offers": [asdict(o) for o in c.journal.journal.offers[-6:]],
    }


# ---------------------------------------------------------------------- 平时写的日志
def follow(c) -> None:
    """把各个服务的变化写进运行日志。只写变了的。"""
    said: dict[str, Callable[..., None]] = {}
    c.statusChanged.connect(lambda key, text: said.setdefault(key, _changed(key, str))(text))  # 没连客户端时每秒都会说一遍
    c.selectionChanged.connect(lambda view: log.info("选海克斯：%s", _selection(view) if view is not None else "收起"))
    c.updates.changed.connect(_changed("更新", lambda s: s["state"] if s.get("percent") else f"{s['state']} {s.get('text', '')}"))
    c.chat.changed.connect(_changed("快捷发话", lambda: c.chat.last))
    c.bench.changed.connect(_changed("替补席", lambda: _bench_line(c.bench)))
    c.post_game.changed.connect(_changed("赛后小结", lambda: f"{c.post_game.state} {c.post_game.problem}"))
    c.players.changed.connect(_changed("队友对手", lambda: _players_line(c.players)))
    c.clientChanged.connect(_changed("客户端", _client_line))


def _changed(name: str, text: Callable[..., str]) -> Callable[..., None]:
    """写成一行日志；和上一次说的一样就不再写。"""
    last = ""

    def write(*args) -> None:
        nonlocal last
        try:
            line = text(*args)
        except Exception as exc:  # noqa: BLE001  记日志不能影响正事
            line = f"写不出来：{exc!r}"
        if line != last:
            last = line
            log.info("%s：%s", name, line)

    return write


def _client_line(snap: ClientSnapshot) -> str:
    live = snap.live
    game = f"，{live.champion_name} {live.level} 级{'，阵亡' if live.is_dead else ''}，装备 {list(live.item_ids)}" if live else ""
    return f"阶段 {snap.phase}，队列 {snap.queue_id}，模式 {snap.mode}，云顶{'开着' if snap.tft_open else '没开'}{game}"


def _bench_line(bench) -> str:
    t = bench.latest
    return f"{t.champion} 试了 {t.times} 次，{t.end or '还在试'}" if t else ""


def _players_line(players) -> str:
    states = [r.state for ally in (True, False) for r in players.rows(ally)]
    return f"{'、'.join(states)} {players.problem}"
