"""找出放不下的文字：页面比窗口宽、标签和按钮放不下、列表里的名字和数字要省略。"""

from __future__ import annotations

from collections.abc import Iterator

from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QLabel, QPushButton, QScrollArea, QWidget

from grandmaster.ui.ingame.pet_menu import ActionList
from grandmaster.ui.widgets.aram.augments import RankList
from grandmaster.ui.widgets.aram.players import PlayerList, PlayerTable
from grandmaster.ui.widgets.aram.post_game import GradeList, GradeTable
from grandmaster.ui.widgets.aram.record import RecordList
from grandmaster.ui.widgets.aram.wording import champion_record_text, kda_text, reasons_text, record_text
from grandmaster.ui.widgets.basic import ElidedLabel
from grandmaster.ui.widgets.gear import GearRow
from grandmaster.ui.widgets.tft.comps import CompRow
from grandmaster.ui.widgets.tft.data import AUGMENTS, DataRow, cells
from grandmaster.ui.widgets.tft.items import StrengthRow
from grandmaster.ui.widgets.tft.table import GroupLabel

Text = tuple[str, str, str, float, int | None]  # 是什么、写的字、字体样式、有多宽的地方、字号（不写用样式里的）


def _ranks(w: RankList) -> Iterator[Text]:
    for score, _ in w.rows:
        yield "排行里的名字", score.augment.name, "cell", w.name_room(), None


def _record(w: RecordList) -> Iterator[Text]:
    for line in w.lines:
        yield "战绩里的名字", line.name, "cell", w.name_width() - 6, None


def _player_list(w: PlayerList) -> Iterator[Text]:
    for line in w.lines:  # 名字太长可以省略，战绩不行
        yield "战绩", record_text(line.row, short=True), "small", w.record_room(), None


def _player_table(w: PlayerTable) -> Iterator[Text]:
    room = w.width() - w.LEFT
    for line in w.lines:
        if line.row.form is not None:
            yield "场均", kda_text(line.row.form), "small", room - w.MARKS_W, None
            yield "英雄战绩", champion_record_text(line.row.form, line.hero), "small", room, None


def _grade_table(w: GradeTable) -> Iterator[Text]:
    for line in w.lines:
        yield "战绩", w.fight_text(line), "small", w.fight_room(), None
        yield "理由", reasons_text(line.grade, line.hero), "small", w.why_room(), None


def _grade_list(w: GradeList) -> Iterator[Text]:
    for line in w.lines:
        yield "战绩", line.fight, "fig-meta", w.FIGHT_W, None
        if line.grade.mark:
            yield "理由", reasons_text(line.grade, line.hero), "small", w.why_room(), 11


def _comp(w: CompRow) -> Iterator[Text]:
    yield "阵容名", w.info.title, "row-title", w.name_room(), 16
    yield "阵容名", w.info.sub, "small", w.name_room(), None


def _gear(w: GearRow) -> Iterator[Text]:
    yield "装备名", w.gear.name, "cell", w.name_room(), None


def _strength(w: StrengthRow) -> Iterator[Text]:
    yield "装备名", w.item.name, "cell", w.name_room(), None
    yield "配方", w.recipe, "small", w.name_room(), None


def _data(w: DataRow) -> Iterator[Text]:
    for i, box in cells(w.width(), w.H):
        if i != AUGMENTS:  # 海克斯三个名字连着写，放不下可以省略，鼠标指着看全的
            yield "表格里的字", w.texts[i], w.style(i)[0], box.width(), w.style(i)[1]


def _group(w: GroupLabel) -> Iterator[Text]:
    yield "组名", w.title, "row-title", w.W - 8, None
    for line in w.lines:
        yield "组名", line, "fig-meta", w.W - 8, None


def _action_list(w: ActionList) -> Iterator[Text]:
    for a in w.actions:
        yield "路飞菜单动作", a.label, "cell", w.width() - 2 * w.PAD, None
        if a.hint:
            yield "路飞菜单提示", a.hint, "micro", w.width() - 2 * w.PAD, None


# 自己画字的控件：每种怎么知道有没有地方。新写了这样的控件就加一行
DRAWN = {RankList: _ranks, RecordList: _record, PlayerList: _player_list, PlayerTable: _player_table, GradeTable: _grade_table,
         GradeList: _grade_list, CompRow: _comp, GearRow: _gear, StrengthRow: _strength, DataRow: _data, GroupLabel: _group,
         ActionList: _action_list}


def _labels(root: QWidget) -> Iterator[str]:
    for lb in root.findChildren(QLabel):
        if not lb.isVisible() or not lb.text() or isinstance(lb, ElidedLabel):
            continue
        if lb.wordWrap():
            need = lb.heightForWidth(lb.width())
            if need > lb.height() + 2:
                yield f"文字高 {need}，只有 {lb.height()}：{lb.text()[:30]}"
        elif max(QFontMetrics(lb.font()).horizontalAdvance(x) for x in lb.text().split("\n")) > lb.width() + 1:
            yield f"文字比标签宽：{lb.text()[:30]}"


def cramped(root: QWidget, theme) -> list[str]:
    """这个窗口里现在看得见的，哪些放不下。"""
    out = []
    for area in root.findChildren(QScrollArea):
        if area.isVisible() and (over := area.widget().width() - area.viewport().width()) > 1:
            out.append(f"页面比窗口宽 {over} 像素，右边会被切掉")
    out += _labels(root)
    out += [f"按钮文字放不下：{b.text()}" for b in root.findChildren(QPushButton)
            if b.isVisible() and b.sizeHint().width() > b.width() + 1]
    for kind, texts in DRAWN.items():
        for w in root.findChildren(kind):
            if w.isVisible():
                out += [f"{what}要省略：{text}" for what, text, style, room, px in texts(w)
                        if QFontMetrics(theme.font(style, px)).horizontalAdvance(text) > room]
    return out
