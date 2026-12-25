"""现在是这一局第几次选海克斯。只有规则，不碰 Qt。

游戏不直接告诉我们，所以数选卡界面出现过几次，再用等级封顶、用屏幕上的卡校正：

- 和上一次有同样的卡，就还是同一次（重随，或者计分板挡了一下）；出过的海克斯后面几轮不会再出；
- 整组都换了，就是下一次；
- 程序在对局中途才打开时，按等级算前面几次都选过了。
"""

from __future__ import annotations

from collections.abc import Iterable

from grandmaster.engine.aram.rounds import ROUNDS, earned_rounds, fit_round


class RoundTracker:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        """新的一局。"""
        self.current: int | None = None  # 第几次；还没见过选卡界面时为空
        self.seen: set[int] = set()  # 这一局出现过的海克斯
        self._screen: set[int] = set()  # 这一次出现过的（含重随掉的）

    def see(self, augment_ids: Iterable[int], level: int = 0) -> int:
        """屏幕上现在是这几张卡，返回第几次。level：英雄等级，0 表示不知道。"""
        ids = set(augment_ids)
        earned = earned_rounds(level) if level > 0 else None
        if self.current is None:
            self.current = fit_round(earned or 1, ids, earned)
        elif not ids & self._screen:
            self.current = fit_round(min(self.current + 1, earned or ROUNDS[-1], ROUNDS[-1]), ids, earned)
            self._screen = set()
        self._screen |= ids
        self.seen |= ids
        return self.current
