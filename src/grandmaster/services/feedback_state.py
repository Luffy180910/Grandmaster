"""记问题时把当时的状态写成一份能存的数据，以及平时往运行日志里写发生了什么。

这里是两个模式都有的，各个模式自己的在 ``aram/feedback_state.py``、``tft/feedback_state.py``，由控制器拼到一起。
别人的名字、编号和战绩一样都不写：一项一项挑着拿，不要改成把整个对象倒出来，
``ClientSnapshot.seats``、``PlayerRow``、``Fighter`` 里都有别人的东西。
"""

from __future__ import annotations

import platform
import traceback
from dataclasses import asdict
from typing import Any, Callable

from grandmaster.game.mode import MODE_LABELS, TFT
from grandmaster.services.models import PHASE_LABELS, ClientSnapshot
from grandmaster.system.elevation import is_admin
from grandmaster.system.log import log
from grandmaster.version import app_version

PERSONAL = ("nickname", "motto", "avatar_path", "homepage", "fan_group", "chat_lines")  # 和问题没关系的设置
Parts = dict[str, Callable[[], Any]]  # 每一段叫什么、怎么读


def where(snap: ClientSnapshot) -> str:
    """当时在哪里，写在列表里：「大乱斗游戏中」。"""
    if snap.tft_open and snap.mode == TFT and not snap.in_game:
        return "开着云顶"
    if snap.phase in (None, "None"):
        return "游戏中" if snap.in_game else "没在打"
    return MODE_LABELS.get(snap.mode or "", "") + PHASE_LABELS.get(snap.phase, snap.phase)


# ---------------------------------------------------------------------- 当时的状态
def parts(c) -> Parts:
    """c 是 Controller。"""
    return {
        "app": lambda: {"version": app_version(), "admin": is_admin(), "system": platform.platform()},
        "client": lambda: _client(c.snapshot),
        "chat": lambda: {"last": c.chat.last, "note": c.chat.note, "where": c.chat.where},
        "updates": lambda: c.updates.diagnostics().splitlines(),
        "settings": lambda: {k: v for k, v in asdict(c.settings).items() if k not in PERSONAL},
    }


def read(parts: Parts) -> dict:
    """哪一段拿不到就写上原因，别的照记：出问题的可能正是那一段。"""
    out = {}
    for name, look in parts.items():
        try:
            out[name] = look()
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


# ---------------------------------------------------------------------- 平时写的日志
def follow(c) -> None:
    """把各个服务的变化写进运行日志。只写变了的。"""
    said: dict[str, Callable[..., None]] = {}
    c.statusChanged.connect(lambda key, text: said.setdefault(key, when_changed(key, str))(text))  # 没连客户端时每秒都会说一遍
    c.updates.changed.connect(when_changed("更新", lambda s: s["state"] if s.get("percent") else f"{s['state']} {s.get('text', '')}"))
    c.chat.changed.connect(when_changed("快捷发话", lambda: c.chat.last))
    c.clientChanged.connect(when_changed("客户端", _client_line))


def when_changed(name: str, text: Callable[..., str]) -> Callable[..., None]:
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
