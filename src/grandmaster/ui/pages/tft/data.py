"""云顶的数据页：自己打过的每一局列成表，点列名排序，按模式筛选，可以导出。点一局去「对局」页看细的。"""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QStandardPaths, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QHBoxLayout

from grandmaster.data.tft.journal import SOLO
from grandmaster.engine.tft.review import record, reviews
from grandmaster.engine.tft.table import KINDS, Row, build, game_sheet, of_kind, round_sheet, sort_rows
from grandmaster.services.tft.export import export, rounds_path
from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.tft.common import TftPage
from grandmaster.ui.widgets.basic import Segmented, button, clear_layout, label, link_button, rule
from grandmaster.ui.widgets.blank import Blank
from grandmaster.ui.widgets.tft.data import DataRow, SortHeader
from grandmaster.ui.widgets.tft.fade import Fader

PAGE = 50
OFF = "先在「对局」页打开「记录我的云顶对局」。"
ON = "登录云顶客户端以后，会自动读你这个赛季的对局。"
WHAT = "打完的每一局都会列在这里：名次、阵容、海克斯、伤害、剩多少金币，可以排序，也可以导出。"
PRIVATE = "记录只存在这台电脑上，不上传。表里只有你自己的，同一局里别人的不会存。"
NOTE = ("点列名排序，点一局去「对局」页看每个回合。名次、阵容、伤害这些来自云顶客户端的战绩，海克斯是局中读屏记下的，选了哪张是猜的。"
        "画着短横的是没有记到：伤害、淘汰、剩金币是后来才开始记的，客户端里翻不到的旧对局补不上。")
SHEETS = ("导出的是两个 CSV 文件，用 Excel 或者 WPS 打开：一个一局一行，带完整的弈子、装备、羁绊和每次给过的海克斯；"
          "一个每回合一行，是金币、等级、血量。最多存最近 500 局，想一直留着的话隔一阵导出一次。")
FAILED = "没有导出。文件正开着的话先关掉，或者换个文件夹"
TAKEN = "没有导出。那里已经有一个同名的每回合表格，换个名字"


class TftDataPage(TftPage):
    gamePicked = Signal(str)  # 点了一局

    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "数据")
        self.table: list[Row] = []
        self.rows: list[DataRow] = []
        self.kind, self.shown = "all", PAGE
        self.folder = Path(QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation))  # 上次导出到哪里
        self.btn_export = button("导出表格", self._export)
        self.add_head(self.verdict, self.btn_export)
        self.tabs = Segmented(list(KINDS.items()), self.kind)
        self.tabs.changed.connect(self._show_kind)
        self.said = label("", "faint")
        self.btn_folder = link_button("打开文件夹", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder))))
        bar = QHBoxLayout()
        bar.setSpacing(18)
        bar.addWidget(self.tabs)
        bar.addStretch(1)
        bar.addWidget(self.said)
        bar.addWidget(self.btn_folder)
        self.body.addSpacing(10)
        self.body.addLayout(bar)
        self.head = SortHeader(self.theme)
        self.head.changed.connect(self._from_top)
        self.groups.addWidget(self.head)
        self.body.addLayout(self.groups)
        self.fader = Fader(self)
        self.blank = Blank(self.theme, PRIVATE)
        self.body.addWidget(self.blank)
        self.btn_more = button(f"再看 {PAGE} 局", self._more)
        more = QHBoxLayout()
        more.addWidget(self.btn_more)
        more.addStretch(1)
        self.body.addLayout(more)
        self.notes = [self.add_note(NOTE), self.add_note(SHEETS)]
        self.body.addStretch(1)
        self._say("")
        self.c.journal.changed.connect(self.refresh)
        self.refresh()

    # ------------------------------------------------------------------ 内容
    def refresh(self) -> None:
        journal, tft = self.c.journal, self.c.tft
        games = journal.journal.games
        ready = bool(games) and self.has_catalog()
        details = journal.details.games
        self.table = build(reviews(games, journal.journal.offers, tft.ratings, tft.catalog, journal.journal.tracks, details),
                           details, tft.catalog) if ready else []
        self.blank.setVisible(not games)
        if not games:
            self.retry.hide()
            self.verdict.set_placeholder("还没有对局记录", (ON if self.c.settings.tft_record else OFF) + WHAT)
        for w in (self.tabs, self.head, self.btn_export, *self.notes):
            w.setVisible(ready)
        self._fill()

    def picked(self) -> list[Row]:
        """现在选的模式、现在的顺序。"""
        return sort_rows(of_kind(self.table, self.kind), self.head.key, self.head.descending)

    def _fill(self) -> None:
        clear_layout(self.groups, keep=1)  # 第一个是列名
        rows = self.picked()
        self.rows = [DataRow(self.theme, r) for r in rows[:self.shown]]
        for row in self.rows:
            row.clicked.connect(lambda gid=row.row.game.id: self.gamePicked.emit(gid))
            self.groups.addWidget(rule())
            self.groups.addWidget(row)
        self.fader.set_rows(self.rows)
        self.btn_more.setVisible(len(rows) > self.shown)
        self.btn_export.setEnabled(bool(rows))
        if self.table:
            self._show_record(rows)

    def _show_record(self, rows: list[Row]) -> None:
        if not rows:
            self.verdict.set_placeholder(f"没有{KINDS[self.kind]}的对局", "换一个模式看看。")
            return
        solo = [r.game for r in rows if r.game.queue in SOLO]
        mine, rest = record(solo), len(rows) - len(solo)
        if mine is None:
            self.verdict.set_text(f"{len(rows)} 局{KINDS[self.kind] if self.kind != 'all' else ''}",
                                  "双人作战和狂暴模式的名次不是一回事，不算平均。")
            return
        self.verdict.set_text(f"{mine.games} 局平均第 {mine.avg:.2f} 名",
                              f"前四 {mine.top4:.0%}，第一 {mine.win:.0%}，平均名次的误差约 ±{mine.margin:.1f} 名。"
                              + (f"另有 {rest} 局是别的模式，不算在平均里。" if rest else ""))

    # ------------------------------------------------------------------ 筛选、排序、往下看
    def _show_kind(self, kind: str) -> None:
        self.kind = kind
        self._from_top()

    def _from_top(self) -> None:
        self.shown = PAGE
        self._fill()

    def _more(self) -> None:
        self.shown += PAGE
        self._fill()

    # ------------------------------------------------------------------ 导出
    def _say(self, text: str, done: bool = False) -> None:
        self.said.setText(text)
        self.btn_folder.setVisible(done)

    def ask_path(self) -> Path | None:
        """存到哪里。已经有同名的文件时，系统会问要不要替换。"""
        dialog = QFileDialog(self, "导出云顶对局", str(self.folder), "CSV 表格 (*.csv)")
        dialog.setAcceptMode(QFileDialog.AcceptSave)
        dialog.setDefaultSuffix("csv")
        dialog.selectFile(f"云顶对局 {time.strftime('%Y-%m-%d')}.csv")
        path = Path(dialog.selectedFiles()[0]) if dialog.exec() else None
        dialog.deleteLater()
        return path

    def _export(self) -> None:
        """导出现在选的模式的全部对局，不只是列出来的这几十局。"""
        rows, path = self.picked(), self.ask_path()
        if path is None:
            return
        self.folder = path.parent
        if not path.exists() and rounds_path(path).exists():  # 系统只问过第一个要不要替换，第二个不能悄悄换掉
            self._say(TAKEN)
            return
        try:
            export(path, game_sheet(rows), round_sheet(rows))
        except OSError:
            self._say(FAILED)
            return
        self._say(f"导出了 {len(rows)} 局{KINDS[self.kind] if self.kind != 'all' else ''}，两个文件", done=True)
