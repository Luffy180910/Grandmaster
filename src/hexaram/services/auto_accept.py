"""自动接受对局：找到对局后先倒数几秒，没有取消才替玩家点接受。

整个程序只有这里会替玩家操作客户端，所以默认关闭，设置 ``auto_accept`` 打开后才工作，并且守着这几条：

- 倒数时屏幕上有小窗，随时能取消；取消只管这一次，之后自己在客户端里决定；
- 自己已经点过接受或拒绝的，以自己点的为准；
- 只点接受，不自动排队、不自动选人。
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QObject, QTimer, Signal

from hexaram.config import Settings
from hexaram.services.game_watcher import GameWatcher
from hexaram.services.models import READY_CHECK, ClientSnapshot

COUNTDOWN_S = 5  # 留给玩家取消的时间
LATEST_S = 8  # 确认框只开十秒左右，最迟在弹出后这么久接受


def countdown(elapsed: float) -> int:
    """倒数几秒。平时是 5 秒；确认框弹出来有一会儿了才看到（客户端卡了、刚打开开关），就少数几秒。"""
    return max(1, min(COUNTDOWN_S, int(LATEST_S - elapsed)))


@dataclass(frozen=True)
class AcceptState:
    """小窗上要写什么。"""

    left: int = 0  # 还有几秒自动接受
    failed: bool = False  # 没接受成功，要玩家自己去点


class AutoAccept(QObject):
    changed = Signal(object)  # AcceptState；None 是不用显示

    def __init__(self, settings: Settings, game: GameWatcher, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings, self.game = settings, game
        self.state: AcceptState | None = None
        self._done = False  # 这一次已经有结果：接受过、取消了，或者玩家自己点了
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        game.changed.connect(self._on_client)
        game.accepted.connect(self._on_accepted)

    def stop(self) -> None:
        self._timer.stop()

    def cancel(self) -> None:
        """这一次不自动接受了。客户端里的确认框还在，玩家可以自己点。"""
        self._finish()

    def _finish(self) -> None:
        self._timer.stop()
        self._done = True
        self._show(None)

    def _on_client(self, snap: ClientSnapshot, _prev: ClientSnapshot) -> None:
        if snap.phase != READY_CHECK:
            self._timer.stop()
            self._show(None)
            if snap.phase is not None:  # 断开时读不到阶段，不能当作这次已经结束：取消过的，连上以后不能又数起来
                self._done = False
            return
        check = snap.ready_check
        if check is None:  # 没打开，或者这一下没读到
            return
        if not check.waiting:
            self._finish()  # 自己点过了
        elif self.settings.auto_accept and not self._done and not self._timer.isActive():
            self._timer.start()
            self._show(AcceptState(left=countdown(check.elapsed)))

    def _tick(self) -> None:
        left = self.state.left - 1 if self.state is not None else 0
        if left > 0 and self.settings.auto_accept:
            self._show(AcceptState(left=left))
            return
        self._finish()
        if self.settings.auto_accept:  # 倒数时把开关关掉的，不接受
            self.game.accept_ready_check()

    def _on_accepted(self, ok: bool) -> None:
        if not ok and self.game.snapshot.phase == READY_CHECK:
            self._show(AcceptState(failed=True))

    def _show(self, state: AcceptState | None) -> None:
        if state != self.state:
            self.state = state
            self.changed.emit(state)
