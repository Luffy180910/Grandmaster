"""现在是这一局第几次选海克斯，以及各轮出现过的稀有度。只有规则，不碰 Qt。

游戏不直接告诉我们，所以数选卡界面出现过几次，再用等级封顶、用屏幕上的卡校正：

- 和上一次有同样的卡，就还是同一次（重随，或者计分板挡了一下）；出过的海克斯后面几轮不会再出；
- 整组都换了，就是下一次；
- 程序在对局中途才打开时，按等级算前面几次都选过了；
- 顺带记录每一轮的稀有度，供下一轮混池重随按马尔可夫条件转移概率计算。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from grandmaster.engine.aram.rounds import ROUNDS, earned_rounds, fit_round


class RoundTracker:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        """新的一局。"""
        self.current: int | None = None  # 第几次；还没见过选卡界面时为空
        self.seen: set[int] = set()  # 这一局出现过的海克斯
        self.rarities: dict[int, str] = {}  # 各轮记录到的稀有度（用于下一轮马尔可夫转移）
        self._screen: set[int] = set()  # 这一次出现过的（含重随掉的）

    def see(
        self,
        augment_ids: Iterable[int],
        level: int = 0,
        augment_stages: Mapping[int, tuple[int, ...]] | None = None,
    ) -> int:
        """屏幕上现在是这几张卡，返回第几次。level：英雄等级，0 表示不知道。"""
        ids = set(augment_ids)
        earned = earned_rounds(level) if level > 0 else None
        if self.current is None:
            self.current = fit_round(earned or 1, ids, earned, augment_stages=augment_stages)
        elif not ids & self._screen:
            self.current = fit_round(
                min(self.current + 1, earned or ROUNDS[-1], ROUNDS[-1]),
                ids,
                earned,
                augment_stages=augment_stages,
            )
            self._screen = set()
        self._screen |= ids
        self.seen |= ids
        return self.current

    def record_rarity(self, round_no: int | None, rarity: str | None) -> None:
        """记下这一轮的稀有度（仅在首次或未记录时写入，避免混池重随覆盖）。"""
        if round_no in ROUNDS and rarity and round_no not in self.rarities:
            self.rarities[round_no] = rarity

    def prev_rarity(self, round_no: int | None) -> str | None:
        """返回上一轮记录到的稀有度；第 1 轮或未记录时返回 None。"""
        if round_no is None or round_no <= 1:
            return None
        return self.rarities.get(round_no - 1)

    def prev_rarities(self, round_no: int | None) -> tuple[str, ...]:
        """返回第 1 轮到上一轮的完整稀有度序列；有任意一轮缺失时返回空元组。"""
        if round_no is None or round_no <= 1:
            return ()
        seq = [self.rarities.get(r) for r in range(1, round_no)]
        return tuple(seq) if all(seq) else ()
