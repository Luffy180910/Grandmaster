"""替补席测试页：自定义房间里点一下替补席上的英雄，冷却一结束就换，把每次用了多久列出来。只在试用版里有。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from hexaram.data.icon_urls import champion_icon_url
from hexaram.services.bench_test import CANCELLED, GONE, KEEP, LANDED, LEFT, NOT_CUSTOM, OFFLINE, Try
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
EMPTY_SUB = "先在客户端里选好自己的卡，没选的会放到替补席上。一直是空的，就换成全随机的房间再试。"
NO_BENCH = "这个房间没有替补席"
SUB = ("点一下就行，冷却中的也能点：先排上，冷却一结束马上换。再点一次取消，点别的就改排别的。"
       "想看冷却中点是什么样，先换一次，再马上点另一个。")
NOTE = ("冷却由服务器管：提前发过去，客户端回应成功，英雄不动。所以跳不过去，只能守着，一结束就换。"
        "要等三秒的有三种：英雄刚放上替补席，选人刚进入最后阶段，自己刚换过一次。"
        "「开始冷却以后」三秒左右换到是正常的，要是早很多，才说明提前点也有用。")
NAMES = ("时间", "英雄", "点的时候", "试了几次", "结果")


def when_text(t: Try) -> str:
    if t.early:
        return "初选还没结束"
    return f"冷却还剩 {t.cooling:.1f} 秒" if t.cooling else "冷却过了"


def result_text(t: Try) -> str:
    said, status = (t.reply.message, t.reply.status) if t.reply else ("", 0)
    if t.end == LANDED:
        return f"换到了，{'开始冷却' if t.from_lock else '点了'}以后 {t.took:.2f} 秒"
    known = {"": "等着换", CANCELLED: "取消了", GONE: "替补席上没有它了", LEFT: "选人结束了",
             NOT_CUSTOM: "客户端说不是自定义房间，没有发", OFFLINE: f"没连上客户端（{said}）"}
    return known.get(t.end) or (f"没换到，客户端不让换（{said or status}）" if status >= 300 else "没换到，客户端一直回应成功")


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
        self.button = QPushButton()
        self.button.setProperty("kind", "primary")
        self.button.clicked.connect(lambda: page.c.bench.swap(champion))
        for w in (icon, self.name, self.cooling, self.button):
            col.addWidget(w, 0, Qt.AlignHCenter)
        self.refresh()

    def refresh(self) -> None:
        bench = self.page.c.bench
        waiting = bench.want is not None and bench.want.champion == self.champion
        left = bench.cooling(self.champion)
        if bench.early:
            text = "初选完就换" if waiting else "初选中"
        elif left:
            text = f"{left:.1f} 秒后换" if waiting else f"冷却还剩 {left:.1f} 秒"
        else:
            text = "正在换" if waiting else "冷却过了"
        self.cooling.setText(text)
        self.button.setText("取消" if waiting else "换")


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
        if test.custom is False:
            self.verdict.set_placeholder(MATCHED, MATCHED_SUB)
        elif test.session is None:
            self.verdict.set_placeholder(WAITING, HOW)
        elif not test.session.bench_enabled:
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
            texts = (t.clock, self.champion_name(t.champion), when_text(t), f"{t.times} 次", result_text(t)) if t else [""] * len(NAMES)
            for cell, text in zip(row, texts):
                cell.setText(text)
                cell.setVisible(t is not None)
