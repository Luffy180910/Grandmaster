"""鼠标指着一行时，旁边的行退后。"""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, QObject, QPointF  # noqa: E402
from PySide6.QtGui import QEnterEvent  # noqa: E402
from PySide6.QtWidgets import QWidget  # noqa: E402

from grandmaster.ui.theme import motion  # noqa: E402
from grandmaster.ui.widgets.tft.fade import Fader  # noqa: E402
from tests.helpers import wait_for  # noqa: E402

HERE = QPointF(1, 1)


def test_neighbours_step_back_when_one_row_is_pointed_at(qapp):
    owner, rows = QObject(), [QWidget() for _ in range(3)]
    fader = Fader(owner)
    fader.set_rows(rows)
    qapp.sendEvent(rows[1], QEnterEvent(HERE, HERE, HERE))
    assert [r.level for r in rows] == [motion.DIM, 1.0, motion.DIM]
    qapp.sendEvent(rows[1], QEvent(QEvent.Type.Leave))
    assert [r.level for r in rows] == [1.0] * 3
    qapp.sendEvent(rows[0], QEnterEvent(HERE, HERE, HERE))
    fader.set_rows(rows[:2])  # 换了一批，上一次指着哪一行不算数了
    assert [r.level for r in rows[:2]] == [1.0, 1.0]


def test_steps_back_slowly_on_a_real_window(qapp, monkeypatch):
    monkeypatch.setattr(motion, "allowed", lambda: True)
    owner, rows = QObject(), [QWidget() for _ in range(2)]
    fader = Fader(owner)
    fader.set_rows(rows)
    qapp.sendEvent(rows[0], QEnterEvent(HERE, HERE, HERE))
    assert rows[1].level > motion.DIM  # 刚开始，还没退到底
    assert wait_for(lambda: rows[1].level == motion.DIM) and rows[0].level == 1.0
