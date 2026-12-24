"""队友对手页：这一局的队友和对手最近打得怎么样。打开开关才查，离开这一局就清掉。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QWidget

from grandmaster.engine.aram.players import side
from grandmaster.services.aram.players import DONE, READING
from grandmaster.services.models import ClientSnapshot
from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.base import Page
from grandmaster.ui.widgets.aram.players import PlayerLine, PlayerTable
from grandmaster.ui.widgets.basic import COLUMN_GAP, Toggle, Verdict, label
from grandmaster.ui.widgets.blank import Blank

OFF = "可以看队友和对手最近的战绩"
WHAT = ("打开右边的开关以后，进选人时查四个队友，进了加载界面再查对面五个人：最近一二十局里打了几局海斗、赢了几局。"
        "这一页、选人面板和加载界面上都会显示。")
WAITING = "等你进选人"
WAITING_SUB = "进选人时查四个队友，进了加载界面再查对面五个人。只查海克斯大乱斗。"
OFFLINE = "没连上英雄联盟客户端"
FORGET = "只看这一局里的人，离开这一局就清掉。"
NOTE = ("每个人最多查得到最近一二十局。小方块是最近十局的输赢，左边最新，实心是赢。最近没打过海斗的，写的是其他模式。"
        "局数这么少，胜率高低多半是运气，看个大概就好。")
RISK = ("只查这一局里的人，读的是你自己的客户端。名字被游戏藏起来的、自己设成不公开战绩的不查。"
        "查到的只放在内存里，离开这一局就清掉，不存文件，不上传，也不会发到聊天里。"
        "腾讯和 Riot 没有说过允许这样查，开了会多一份账号风险，请自行判断。")


class PlayersPage(Page):
    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "队友对手")
        self.verdict = Verdict(self.theme, OFF)
        self.toggle = Toggle(self.theme, "查队友和对手的战绩")
        self.toggle.setChecked(ctx.settings.lookup_players)
        self.toggle.toggled.connect(self._toggled)
        self.add_head(self.verdict, self.toggle)
        self.columns = QWidget()
        row = QHBoxLayout(self.columns)
        row.setContentsMargins(0, 8, 0, 0)
        row.setSpacing(COLUMN_GAP)
        self.mates, self.foes = (PlayerTable(self.theme, self.icons, title) for title in ("队友", "对面"))
        self.later = label("进了加载界面才知道对面是谁", "faint")
        for w in (self.mates, self.foes, self.later):
            row.addWidget(w, 1, Qt.AlignTop)
        self.body.addWidget(self.columns)
        self.blank = Blank(self.theme, FORGET)
        self.body.addWidget(self.blank)
        self.why = label("", "faint", wrap=True)
        self.body.addWidget(self.why)
        self.note = self.add_note(NOTE)
        self.add_note(RISK)
        self.body.addStretch(1)
        self._connected: bool | None = None
        self.refresh()

    def _toggled(self, on: bool) -> None:
        self.c.players.set_enabled(on)
        self.refresh()

    def refresh(self) -> None:
        mates, foes = (self.lines(ally) for ally in (True, False))
        self.mates.set_lines(mates)
        self.foes.set_lines(foes)
        for w in (self.columns, self.note):
            w.setVisible(bool(mates or foes))
        self.blank.setVisible(not (mates or foes))
        self.foes.setVisible(bool(foes))
        self.later.setVisible(not foes)
        problem = self.c.players.problem
        self.why.setText(f"有人没查到：{problem}，试了三次。")
        self.why.setVisible(bool(problem))
        self._connected = self.c.snapshot.lcu_connected
        if not self.ctx.settings.lookup_players:
            self.verdict.set_placeholder(OFF, WHAT)
        elif mates or foes:
            self._show_total()
        elif self._connected:
            self.verdict.set_placeholder(WAITING, WAITING_SUB)
        else:
            self.verdict.set_placeholder(OFFLINE, WAITING_SUB)

    def lines(self, ally: bool) -> list[PlayerLine]:
        ds = self.c.dataset
        return [PlayerLine(r, ds.champion_name(r.champion) if ds and r.champion else "") for r in self.c.players.rows(ally)]

    def _show_total(self) -> None:
        """两边的海斗胜率。人还没查完时先按查到的算。"""
        mine, theirs = (side(r.form for r in self.c.players.rows(ally)) for ally in (True, False))
        if mine is None and theirs is None:
            states = {r.state for ally in (True, False) for r in self.c.players.rows(ally)}
            if READING in states:
                self.verdict.set_placeholder("正在查")
            elif DONE in states:
                self.verdict.set_placeholder("查到的人最近都没打过海斗")
            else:
                self.verdict.set_placeholder("这几个人的战绩都看不到", "隐藏了名字、设成了不公开，或者没查到。")
            return
        parts = [(who, s) for who, s in (("队友", mine), ("对面", theirs)) if s is not None]
        fewest = min((s for _, s in parts), key=lambda s: s.games)
        self.verdict.set_text(
            "，".join(f"{who}{'胜率 ' if i == 0 else ' '}{s.rate:.0%}" for i, (who, s) in enumerate(parts)),
            "；".join(f"{who} {s.people} 人一共 {s.games} 局海斗，{s.wins} 胜" for who, s in parts)
            + f"。{fewest.games} 局光靠运气就能上下差 {fewest.swing:.0%}。")

    def show_client(self, snap: ClientSnapshot) -> None:
        """客户端连上或断开了，才要改最上面那句话。"""
        if snap.lcu_connected != self._connected:
            self.refresh()
