"""云顶的海克斯页：按白银、黄金、棱彩列出全部海克斯和效果，可以搜索。

这里没有强度：Riot 的对局数据不含海克斯，能统计的只有自己收集对局的网站，所以给一个链接去它们那里看。
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QPushButton, QVBoxLayout, QWidget

from hexaram.data.tft import AUGMENT_TIERS, Augment
from hexaram.ui.context import UiContext
from hexaram.ui.pages.base import Page
from hexaram.ui.pages.tft_comps import CREDIT
from hexaram.ui.widgets.basic import Segmented, Verdict, clear_layout, label
from hexaram.ui.widgets.icons import paint_item_icon

STRENGTH_URL = "https://metabot.gg/en/TFT/{set_no}/augments"
MAX_FOUND = 60


class AugmentIcon(QWidget):
    SIZE = 40

    def __init__(self, page: Page, augment: Augment) -> None:
        super().__init__()
        self.theme, self.icons, self.augment = page.theme, page.icons, augment
        self.setFixedSize(QSize(self.SIZE, self.SIZE))
        self.icons.loaded.connect(lambda _url: self.update())

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        paint_item_icon(p, self.theme, self.icons, QRectF(0, 0, self.SIZE, self.SIZE), self.augment.name, self.augment.icon, False, 7)
        p.end()


class TftAugmentsPage(Page):
    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "海克斯")
        self.shown: list[Augment] = []
        lay = self.body
        head = QHBoxLayout()
        head.setSpacing(16)
        self.verdict = Verdict(self.theme, "正在读取云顶数据")
        self.tabs = Segmented([(str(k), text) for k, text in AUGMENT_TIERS.items()], "1")
        self.tabs.changed.connect(lambda _: self._pick_tier())
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索名字或效果")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(200)
        self.search.textChanged.connect(lambda _: self.show_list())
        head.addWidget(self.verdict, 1)
        head.addWidget(self.tabs, 0, Qt.AlignTop)
        head.addWidget(self.search, 0, Qt.AlignTop)
        lay.addLayout(head)
        link = QHBoxLayout()
        link.setSpacing(12)
        link.addWidget(label("Riot 的对局数据里没有海克斯，所以这里只有效果，没有强度。", "faint"))
        self.btn_strength = QPushButton("去 MetaBot.gg 看强度排行（英文网页）")
        self.btn_strength.setProperty("kind", "link")
        self.btn_strength.setCursor(Qt.PointingHandCursor)
        self.btn_strength.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self.strength_url())))
        link.addWidget(self.btn_strength)
        link.addStretch(1)
        lay.addLayout(link)
        self.list_box = QVBoxLayout()
        self.list_box.setSpacing(18)
        lay.addLayout(self.list_box)
        lay.addSpacing(6)
        lay.addWidget(label(CREDIT, "faint", wrap=True))
        lay.addStretch(1)

    def strength_url(self) -> str:
        catalog = self.c.tft.catalog
        return STRENGTH_URL.format(set_no=catalog.set_no if catalog else 19)

    def refresh(self) -> None:
        if self.c.tft.catalog is not None:
            self.show_list()

    def _pick_tier(self) -> None:
        self.search.blockSignals(True)  # 点了分类就是要看整类，把搜索清掉
        self.search.clear()
        self.search.blockSignals(False)
        self.show_list()

    def show_list(self) -> None:
        catalog = self.c.tft.catalog
        if catalog is None:
            return
        query = self.search.text().strip().lower()
        tier = int(self.tabs.current)
        rows = sorted(catalog.augments.values(), key=lambda a: a.name)
        if query:  # 搜索时三类一起找，名字对上的排前面
            rows = [a for a in rows if query in a.name.lower() or query in a.text.lower()]
            rows.sort(key=lambda a: query not in a.name.lower())
            more = f"，先列 {MAX_FOUND} 个" if len(rows) > MAX_FOUND else ""
            self.verdict.set_text(f"找到 {len(rows)} 个海克斯{more}" if rows else "没有找到")
        else:
            rows = [a for a in rows if a.tier == tier]
            self.verdict.set_text(f"{len(rows)} 个{AUGMENT_TIERS[tier]}海克斯")
        self.shown = rows[:MAX_FOUND] if query else rows
        clear_layout(self.list_box)
        for a in self.shown:
            self.list_box.addWidget(self._row(a, bool(query)))

    def _row(self, a: Augment, with_tier: bool) -> QWidget:
        box = QWidget()
        lay = QHBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        lay.addWidget(AugmentIcon(self, a), 0, Qt.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(3)
        text.addWidget(label(f"{a.name}（{a.tier_label}）" if with_tier else a.name))
        text.addWidget(label(a.text, "muted", wrap=True))
        lay.addLayout(text, 1)
        return box
