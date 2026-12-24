"""替补席测试页：自定义房间里点一下就直接换人，把每次的结果列出来。只在试用版里有。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from hexaram.data.icon_urls import champion_icon_url
from hexaram.services.bench_test import KEEP, Try
from hexaram.ui.context import UiContext
from hexaram.ui.pages.base import Page
from hexaram.ui.widgets.basic import Verdict, clear_layout, label
from hexaram.ui.widgets.icons import HexIcon

WAITING = "等你进自定义房间的选人"
HOW = ("自己开一个大乱斗的自定义房间，英雄选全随机，一个人也行：多出来的英雄会放在替补席上。"
       "自定义房间没有骰子；选人时间到了会直接进游戏，退出就好。")
MATCHED = "这一局是匹配到的，不能用"
MATCHED_SUB = "替补席上的英雄要等几秒才能换，是留给队友的时间。这个测试只在自定义房间里发请求。"
EMPTY = "替补席上还没有英雄"
EMPTY_SUB = "人少、又没选全随机的房间，替补席可能一直是空的。换成全随机再试。"
NO_BENCH = "这个房间没有替补席"
SUB = ("点一下就马上发一次换人，不等客户端界面上的冷却。要趁冷却没过的时候点才测得出来："
       "先换一次，换下来的英雄会重新开始冷却，马上再点它。")
NOTE = ("「回应成功，没换到」说明冷却是服务器在管，提前发没有用；冷却期间也「换到了」，才说明能跳过去。"
        "冷却按三秒算：英雄刚上替补席的时候开始，选人进入最后阶段时整个替补席重新算一次。")
NAMES = ("时间", "英雄", "什么时候点的", "客户端的回应", "结果")


def when_text(t: Try) -> str:
    return f"冷却还剩 {t.cooling:.1f} 秒" if t.cooling else "冷却过了以后"


def reply_text(t: Try) -> str:
    if t.reply is None:
        return "等回应"
    if not t.reply.sent:
        return "没有发"
    said = "成功" if t.reply.status < 300 else f"不让换（{t.reply.status}）"
    return f"{said}，{t.answered_ms} 毫秒"


def result_text(t: Try) -> str:
    if t.landed_ms is not None:
        return f"换到了，{t.landed_ms} 毫秒"
    if not t.over:
        return "在看"
    if t.reply is None:
        return "没换到"
    if not t.reply.sent:
        return f"没连上客户端（{t.reply.message}）" if t.reply.message else "客户端说不是自定义房间"
    return t.reply.message or "没换到"


class BenchSlot(QWidget):
    """替补席上的一个英雄：头像、名字、冷却还剩多久，和换人的按钮。"""

    def __init__(self, page: "BenchTestPage", champion: int) -> None:
        super().__init__()
        self.page, self.champion = page, champion
        self.setFixedWidth(116)
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(6)
        icon = HexIcon(page.theme, page.icons, 72)
        name = page.champion_name(champion)
        icon.set_icon(champion_icon_url(champion), name)
        self.name, self.cooling = label(name), label("", "faint")
        self.button = QPushButton("直接换")
        self.button.setProperty("kind", "primary")
        self.button.clicked.connect(lambda: page.c.bench.swap(champion))
        for w in (icon, self.name, self.cooling, self.button):
            col.addWidget(w, 0, Qt.AlignHCenter)
        self.refresh()

    def refresh(self) -> None:
        left = self.page.c.bench.cooling(self.champion)
        self.cooling.setText(f"冷却还剩 {left:.1f} 秒" if left else "冷却过了")


class BenchTestPage(Page):
    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "替补席测试")
        self.verdict = Verdict(self.theme, WAITING)
        self.add_head(self.verdict)
        self.bench = QHBoxLayout()
        self.bench.setSpacing(16)
        self.bench.setAlignment(Qt.AlignLeft)
        self.body.addLayout(self.bench)
        self.slots: list[BenchSlot] = []
        self.results = QWidget()
        grid = QGridLayout(self.results)
        grid.setContentsMargins(0, 12, 0, 0)
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(8)
        for k, name in enumerate(NAMES):
            grid.addWidget(label(name, "faint"), 0, k)
        last = len(NAMES) - 1  # 客户端说的原因可能很长，要能换行
        self.cells = [[label("", None if k == last else "muted", wrap=k == last) for k in range(len(NAMES))] for _ in range(KEEP)]
        for i, row in enumerate(self.cells):
            for k, cell in enumerate(row):
                grid.addWidget(cell, i + 1, k)
        grid.setColumnStretch(last, 1)
        self.body.addWidget(self.results)
        self.note = self.add_note(NOTE)
        self.body.addStretch(1)
        self.refresh()

    def champion_name(self, champion: int) -> str:
        ds = self.c.dataset
        return ds.champion_name(champion) if ds else str(champion)

    def refresh(self) -> None:
        test = self.c.bench
        ids = test.session.bench_champion_ids if test.custom and test.session else ()
        if test.session is None and test.custom is None:
            self.verdict.set_placeholder(WAITING, HOW)
        elif not test.custom:
            self.verdict.set_placeholder(MATCHED, MATCHED_SUB)
        elif test.session is None or not test.session.bench_enabled:
            self.verdict.set_placeholder(NO_BENCH, HOW)
        elif not ids:
            self.verdict.set_placeholder(EMPTY, EMPTY_SUB)
        else:
            self.verdict.set_text(f"替补席上有 {len(ids)} 个英雄", SUB)
        if [s.champion for s in self.slots] != list(ids):
            clear_layout(self.bench)
            self.slots = [BenchSlot(self, c) for c in ids]
            for s in self.slots:
                self.bench.addWidget(s)
        for s in self.slots:
            s.refresh()
        self.results.setVisible(bool(test.tries))
        self.note.setVisible(bool(ids or test.tries))
        for i, row in enumerate(self.cells):
            t = test.tries[i] if i < len(test.tries) else None
            texts = (t.clock, self.champion_name(t.champion), when_text(t), reply_text(t), result_text(t)) if t else [""] * len(NAMES)
            for cell, text in zip(row, texts):
                cell.setText(text)
                cell.setVisible(t is not None)
