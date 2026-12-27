"""云顶四个页面共用的部分：分组的版式，没下载到数据时怎么说，来源说明。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLayout, QVBoxLayout, QWidget

from grandmaster.data.tft.stats import SOURCE_LABEL
from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.base import Page
from grandmaster.ui.widgets.basic import Verdict, button, rule
from grandmaster.ui.widgets.tft.table import GroupLabel
from grandmaster.ui.wording import games_text

RETRY = "检查一下网络，再点「重新下载」。"
CREDIT = f"统计：{SOURCE_LABEL}。弈子、装备和海克斯资料：国服官网 lol.qq.com/tft。"
RANKED = "数据来自韩服、欧服、美服的排位，国服环境可能不一样。"


class TftPage(Page):
    def __init__(self, ctx: UiContext, name: str, **kw) -> None:
        super().__init__(ctx, name, **kw)
        self.verdict = Verdict(self.theme, "正在读取云顶数据")
        self.retry = button("重新下载", self.c.tft.update)  # 没下载下来时才出现，放在页首下面
        self.retry.hide()
        self.groups = QVBoxLayout()  # 一组一块，左边是标签
        self.groups.setSpacing(0)
        self.c.tft.changed.connect(self.refresh)

    def refresh(self) -> None:
        """资料或统计数据变了，或者没下载下来。"""
        raise NotImplementedError

    # ------------------------------------------------------------------ 数据在不在
    def has_catalog(self) -> bool:
        """弈子、装备这些资料。没有的话在页首写明白怎么办。"""
        return self._ready(self.c.tft.catalog is not None, "云顶资料")

    def has_stats(self) -> bool:
        """外服统计。"""
        return self.has_catalog() and self._ready(self.c.tft.stats is not None, "外服统计")

    def _ready(self, ok: bool, what: str) -> bool:
        failed = not ok and bool(self.c.tft.problem)
        if failed:
            self.verdict.set_placeholder(f"{what}没有下载下来", RETRY)
        elif not ok:
            self.verdict.set_placeholder(f"正在下载{what}")
        self.retry.setVisible(failed)
        return ok

    def stats_text(self) -> str:
        """用的是哪一份统计。"""
        s = self.c.tft.stats
        return f"{s.rank_label}，{s.patch} 版本，{games_text(s.games)}，更新于 {s.updated[:10]}" if s else ""

    # ------------------------------------------------------------------ 版式
    def add_head(self, verdict: QWidget, *tools: QWidget) -> None:
        super().add_head(verdict, *tools)
        self.body.addWidget(self.retry, 0, Qt.AlignLeft)

    def add_group(self, tag: GroupLabel, content: QLayout, spare: int = 0) -> None:
        """上面一条细线，左边一栏标签，右边是这一组的内容。spare：内容不是一行一行的列表时，上下留多少空。"""
        box = QWidget()
        col = QVBoxLayout(box)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        col.addWidget(rule())
        lay = QHBoxLayout()
        lay.setSpacing(0)
        lay.addWidget(tag, 0, Qt.AlignTop)
        content.setContentsMargins(0, spare, 0, spare)
        lay.addLayout(content, 1)
        col.addLayout(lay)
        self.groups.addWidget(box)

    @staticmethod
    def ruled(rows: list[QWidget]) -> QVBoxLayout:
        """一行一行往下排，中间用细线隔开。"""
        col = QVBoxLayout()
        col.setSpacing(0)
        for i, row in enumerate(rows):
            if i:
                col.addWidget(rule())
            col.addWidget(row)
        col.addStretch(1)
        return col
