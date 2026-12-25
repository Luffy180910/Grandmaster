"""检查新版本时，几个地址同时问，再决定听谁的。

原来是一个一个问：国内说没有新版本，再去问 GitHub，接口那条要连着发十来个请求，国内基本每次都等到超时，加起来十几秒。
现在一起问，总共等多久只看最后要等的那一个：

- 国内有新版本：马上用它，不等别的
- 国内说没有：GitHub 那边从一开始就在问，只再等到 ``confirm`` 秒。它是从 GitHub 同步过去的，万一哪次没同步成，不能一直信它
- 国内没回应：GitHub 有了就用 GitHub 的，只给国内留 ``prefer`` 秒，因为国内下载快
- 都没连上：抛 :class:`NoAnswer`，不能当成「已是最新」

这里只有线程和规矩，不认识 Velopack，具体怎么问由 :mod:`grandmaster.system.updater` 给。
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Callable, Sequence

from grandmaster.system.update_sources import UpdateSource


class NoAnswer(RuntimeError):
    """这一组地址都没连上，不知道有没有新版本。"""


@dataclass
class Answer:
    source: UpdateSource
    done: bool = False
    found: object | None = None  # AvailableUpdate；没有新版本时是 None
    note: str = ""  # 查到了但是不能用，写明是什么
    error: str = ""
    seconds: float = 0.0

    @property
    def nothing_new(self) -> bool:
        return self.done and not self.error and self.found is None

    def text(self, waited: float, settled: bool) -> str:
        """写进更新日志的一行。settled：别的地址已经够下结论了，没有再等它。"""
        if not self.done:
            return f"{self.source.name}：" + (f"{waited:.1f} 秒还没有回应，没再等它" if settled else f"没查成（等了 {waited:.1f} 秒没有回应）")
        what = f"没查成（{self.error}）" if self.error else self.note or (
            f"有新版本 {self.found.version}" if self.found else "没有新版本")
        return f"{self.source.name}：{what}，{self.seconds:.1f} 秒"


def pick(group: Sequence[Answer], waited: float, prefer: float, confirm: float, give_up: float) -> Answer | None | str:
    """现在听谁的：有新版本的那个回答，``None`` 是确实没有，``"wait"`` 是再等等；都没连上抛 :class:`NoAnswer`。"""
    mirrors = [a for a in group if a.source.mirror]
    origin = [a for a in group if not a.source.mirror]
    late = waited >= give_up
    for answer in mirrors:
        if answer.found:
            return answer
    found = [a for a in origin if a.found]
    if not found and any(a.nothing_new for a in origin):
        return None  # 国内的是从这里同步过去的，不会比它新
    if found and (late or waited >= prefer or all(a.done for a in mirrors)):
        # 只看得到最新一版的那个地址，隔了几版就要下完整包：接口那条还在查的话等一下，它有中间几版的增量包
        small = next((a for a in found if a.found.is_delta), None)
        if small or late or all(a.done for a in origin):
            return small or found[0]
    if not found and any(a.nothing_new for a in mirrors) and (waited >= confirm or all(a.done for a in origin)):
        return None
    if late or all(a.done for a in group):
        raise NoAnswer
    return "wait"


class Round:
    """一次检查：建好就同时问出去。没等到的线程没法强行结束，留在后台，是守护线程，不影响程序退出。"""

    def __init__(self, asks: Sequence[tuple[UpdateSource, Callable[[], tuple[object | None, str]]]]) -> None:
        """asks：每个地址，和去问它的办法；返回（新版本或者 None，查到了但不能用时的说明）。"""
        self.answers = [Answer(source) for source, _ in asks]
        self._started = time.monotonic()
        self._woken = threading.Event()
        for answer, (_, ask) in zip(self.answers, asks):
            threading.Thread(target=self._run, args=(answer, ask), name="grandmaster-update", daemon=True).start()

    def _run(self, answer: Answer, ask: Callable[[], tuple[object | None, str]]) -> None:
        try:
            answer.found, answer.note = ask()
        except BaseException as exc:  # noqa: BLE001  听别的地址的
            answer.error = str(exc) or type(exc).__name__
        answer.seconds = self.waited
        answer.done = True  # 放在最后：别的线程看到它时，上面几项都已经写好
        self._woken.set()

    @property
    def waited(self) -> float:
        return time.monotonic() - self._started

    def settle(self, group: Sequence[Answer], prefer: float, confirm: float, give_up: float) -> Answer | None:
        """等到这一组有了结论。几个时间都从一开始问的时候算起。"""
        while True:
            self._woken.clear()
            verdict = pick(group, self.waited, prefer, confirm, give_up)
            if verdict != "wait":
                return verdict
            self._woken.wait(0.1)

    def trace(self, settled: bool) -> list[str]:
        waited = self.waited
        return [a.text(waited, settled) for a in self.answers]
