"""记问题时大乱斗这边的状态，和平时写进运行日志的。别人的名字、编号、战绩不写（``services/feedback_state.py``）。"""

from __future__ import annotations

from dataclasses import asdict

from grandmaster.services.aram.coach import SelectionView
from grandmaster.services.feedback_state import Parts, when_changed
from grandmaster.system.log import log


def parts(c) -> Parts:
    """c 是 Controller。"""
    return {"aram": lambda: _aram(c), "scan": lambda: _scan(c.scan)}


def _aram(c) -> dict:
    ds, coach = c.dataset, c.coach
    return {
        "data": asdict(ds.meta) if ds is not None else None, "band": c.settings.band,
        "champion": coach.champion_id, "champion_name": ds.champion_name(coach.champion_id) if ds and coach.champion_id else "",
        "owned_augments": list(coach.owned_augments),
        "selection": _selection(coach.selection), "history": [_selection(v) for v in coach.history],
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


def follow(c) -> None:
    """把大乱斗几个服务的变化写进运行日志。"""
    c.coach.selectionChanged.connect(lambda view: log.info("选海克斯：%s", _selection(view) if view is not None else "收起"))
    c.bench.changed.connect(when_changed("替补席", lambda: _bench_line(c.bench)))
    c.post_game.changed.connect(when_changed("赛后小结", lambda: f"{c.post_game.state} {c.post_game.problem}"))
    c.players.changed.connect(when_changed("队友对手", lambda: _players_line(c.players)))


def _bench_line(bench) -> str:
    t = bench.latest
    return f"{t.champion} 试了 {t.times} 次，{t.end or '还在试'}" if t else ""


def _players_line(players) -> str:
    states = [r.state for ally in (True, False) for r in players.rows(ally)]
    return f"{'、'.join(states)} {players.problem}"
