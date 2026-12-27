"""记问题时云顶这边的状态。"""

from __future__ import annotations

from dataclasses import asdict

from grandmaster.services.feedback_state import Parts


def parts(c) -> Parts:
    """c 是 Controller。"""
    return {"tft": lambda: _tft(c)}


def _tft(c) -> dict:
    now = c.journal.rounds.current
    return {
        "recorder": c.journal.status, "data_problem": c.tft.problem, "rank": c.tft.rank,
        "set": c.tft.catalog.set_no if c.tft.catalog else None,
        "games": len(c.journal.journal.games), "round": asdict(now[1]) if now else None,
        "tracks": [asdict(t) for t in c.journal.journal.tracks[-2:]], "offers": [asdict(o) for o in c.journal.journal.offers[-6:]],
    }
