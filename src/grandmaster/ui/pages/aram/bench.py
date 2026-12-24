"""替补席页：自定义房间里点一下替补席上的英雄就换，不用等客户端上的三秒。匹配到的对局里不能用。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QVBoxLayout, QWidget

from grandmaster.data.icon_urls import champion_icon_url
from grandmaster.services.aram.bench import CANCELLED, GONE, KEEP, LANDED, LEFT, NOT_CUSTOM, OFFLINE, Try
from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.base import Page
from grandmaster.ui.widgets.basic import Verdict, button, clear_layout, label, rule
from grandmaster.ui.widgets.blank import Blank
from grandmaster.ui.widgets.icons import Portrait

WAITING = "等你进自定义房间的选人"
HOW = "开一个大乱斗的自定义房间，英雄选全随机。进了选人，替补席上的英雄会列在这里，点一下就换，不用等客户端上的三秒。"
MATCHED = "这一局是匹配到的，不能用"
MATCHED_SUB = "匹配到的对局里，那三秒是留给队友的，所以只能在自定义房间里用。"
EMPTY = "替补席上还没有英雄"
EMPTY_SUB = "先在客户端里选好自己的卡，没选的会放到替补席上。一直是空的，就换成全随机的房间再试。"
NO_BENCH = "这个房间没有替补席"
SUB = "点一下就换，冷却中的也能点。没马上换到会接着试几秒，再点一次取消。"
BLANK = "只在自定义房间里能用，你点了才换。"
NOTE = ("初选还没结束时，别人没选的卡换不了：点了先排着，能换了马上换。"
        "房间里还有别人的话，先跟他们说一声：他们那边还是要等三秒。")
RISK = ("一次只换你点的那一个，不会自己挑，也不会自己换。匹配到的对局里不能用。"
        "腾讯和 Riot 没有说过允许用别的软件换人，用了会多一份账号风险，请自行判断。")
NAMES = ("时间", "英雄", "点的时候", "结果")
ACROSS = 5  # 一排放几个：窗口最窄时也放得下
SLOT_W = 128


def when_text(t: Try) -> str:
    if t.early:
        return "初选还没结束"
    return f"冷却还剩 {t.cooling:.1f} 秒" if t.cooling else "不在冷却"


def result_text(t: Try) -> str:
    said, status = (t.reply.message, t.reply.status) if t.reply else ("", 0)
    known = {"": "等着换", LANDED: f"换到了，{t.took:.2f} 秒", CANCELLED: "取消了", GONE: "替补席上没有它了", LEFT: "选人结束了",
             NOT_CUSTOM: "客户端说不是自定义房间，没有换", OFFLINE: f"没连上客户端（{said}）"}
    return known.get(t.end) or (f"没换到，客户端不让换（{said or status}）" if status >= 300 else f"没换到，试了 {t.times} 次")


class Slot(QWidget):
    """替补席上的一个英雄：头像、名字、现在能不能换，和换的按钮。"""

    def __init__(self, page: "BenchPage", champion: int) -> None:
        super().__init__()
        self.page, self.champion = page, champion
        self.setFixedWidth(SLOT_W)
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(6)
        name = page.champion_name(champion)
        icon = Portrait(page.theme, page.icons, 72)
        icon.set_icon(champion_icon_url(champion), name)
        self.name, self.state = label(name, "muted"), label("", "faint")
        self.button = button("换", lambda: page.c.bench.swap(champion))
        for w in (icon, self.name, self.state, self.button):
            col.addWidget(w, 0, Qt.AlignLeft)
        self.refresh()

    def refresh(self) -> None:
        bench = self.page.c.bench
        waiting = bench.want is not None and bench.want.champion == self.champion
        left = bench.cooling(self.champion)
        if waiting:
            text = "初选完就换" if bench.early else "正在换"
        elif bench.early:
            text = "初选中"
        else:
            text = f"冷却还剩 {left:.1f} 秒" if left else "可以换"
        self.state.setText(text)
        self.button.setText("取消" if waiting else "换")


class Results(QWidget):
    """最近点的几次，新的在上面。"""

    def __init__(self) -> None:
        super().__init__()
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 18, 0, 0)
        grid.setHorizontalSpacing(32)
        grid.setVerticalSpacing(9)
        for k, name in enumerate(NAMES):
            grid.addWidget(label(name, "chrome"), 0, k)
        last = len(NAMES) - 1  # 客户端说的原因可能很长，要能换行
        self.rows = []
        for i in range(KEEP):
            line = rule()
            cells = [label("", role, wrap=k == last) for k, role in enumerate(("data", "muted", "faint", "muted"))]
            grid.addWidget(line, 2 * i + 1, 0, 1, len(NAMES))
            for k, cell in enumerate(cells):
                grid.addWidget(cell, 2 * i + 2, k)
            self.rows.append((line, cells))
        grid.setColumnStretch(last, 1)

    def show_tries(self, tries: list[Try], name) -> None:
        for i, (line, cells) in enumerate(self.rows):
            t = tries[i] if i < len(tries) else None
            for w in (line, *cells):
                w.setVisible(t is not None)
            if t is not None:
                for cell, text in zip(cells, (t.clock, name(t.champion), when_text(t), result_text(t))):
                    cell.setText(text)


class BenchPage(Page):
    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "替补席")
        self.verdict = Verdict(self.theme, WAITING)
        self.add_head(self.verdict)
        self.blank = Blank(self.theme, BLANK)
        self.body.addWidget(self.blank)
        self.wall = QGridLayout()
        self.wall.setContentsMargins(0, 8, 0, 0)
        self.wall.setHorizontalSpacing(12)
        self.wall.setVerticalSpacing(24)
        self.wall.setAlignment(Qt.AlignLeft)
        self.body.addLayout(self.wall)
        self.slots: list[Slot] = []
        self.results = Results()
        self.body.addWidget(self.results)
        self.note = self.add_note(NOTE)
        self.add_note(RISK)
        self.body.addStretch(1)
        self.refresh()

    def champion_name(self, champion: int) -> str:
        ds = self.c.dataset
        return ds.champion_name(champion) if ds else str(champion)

    def refresh(self) -> None:
        bench = self.c.bench
        ids = bench.session.bench_champion_ids if bench.custom and bench.session else ()
        if bench.custom is False:
            self.verdict.set_placeholder(MATCHED, MATCHED_SUB)
        elif bench.session is None:
            self.verdict.set_placeholder(WAITING, HOW)
        elif not bench.session.bench_enabled:
            self.verdict.set_placeholder(NO_BENCH, HOW)
        elif not ids:
            self.verdict.set_placeholder(EMPTY, EMPTY_SUB)
        else:
            self.verdict.set_text(f"替补席上有 {len(ids)} 个英雄", SUB)
        if [s.champion for s in self.slots] != list(ids):
            clear_layout(self.wall)
            self.slots = [Slot(self, c) for c in ids]
            for i, s in enumerate(self.slots):
                self.wall.addWidget(s, i // ACROSS, i % ACROSS)
        for s in self.slots:
            s.refresh()
        self.results.show_tries(bench.tries, self.champion_name)
        self.results.setVisible(bool(bench.tries))
        self.blank.setVisible(not ids and not bench.tries)
        self.note.setVisible(bool(ids))
