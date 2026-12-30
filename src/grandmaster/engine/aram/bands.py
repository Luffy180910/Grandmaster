"""分段对比：同一张海克斯，前 5% 玩家和娱乐局玩家用起来差多少。

每个分段各自算「这张卡的胜率 − 该英雄在本分段的总体胜率」（Δ），两个 Δ 相减就是分段差：

    分段差 = Δ前5% − Δ娱乐局

正数表示高分段玩家用这张卡更占便宜，负数表示娱乐局更占便宜。

英雄 × 海克斯有两万多个组合，只看差值会把大量运气当成规律（高分段很多组合只有一两百局）。
所以只保留同时满足下面三条的：

- 两个分段各至少 ``min_games`` 局；
- 差值超过随机波动的 ``min_z`` 倍（默认 3 倍，两万多个组合里纯运气只会冒出六十个左右）；
- 差值至少 ``min_gap_pp`` 个百分点，太小的差别没有实际意义。

和单张卡的 Δ 一样，这是相关关系：只说明高分段玩家拿这张卡时赢得更多（或更少），
不说明原因。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from grandmaster.data.aram import Champion, Record, read_aramkit_band_records, read_band_records

HIGH_BAND = "high"
CASUAL_BAND = "casual"
HIGH_LABEL = "前 5%"
CASUAL_LABEL = "娱乐局"


@dataclass(frozen=True)
class BandGap:
    champion_id: int
    augment_id: int
    high_delta_pp: float  # 前 5%：这张卡的胜率 − 本英雄在前 5% 的总体胜率
    casual_delta_pp: float  # 娱乐局：同上
    high_games: int
    casual_games: int
    z: float  # 差值是随机波动的几倍

    @property
    def gap_pp(self) -> float:
        return self.high_delta_pp - self.casual_delta_pp

    @property
    def favors_high(self) -> bool:
        return self.gap_pp > 0

    @property
    def short(self) -> str:
        """表格和游戏内提示用的短文字，例如「高分段 +4.7」。"""
        side = "高分段" if self.favors_high else "娱乐局"
        return f"{side} +{abs(self.gap_pp):.1f}"

    @property
    def text(self) -> str:
        if self.favors_high:
            return f"高分段用得更好：前 5% 玩家拿这张比娱乐局多赢 {self.gap_pp:.1f}%"
        return f"娱乐局用得更好：前 5% 玩家拿这张比娱乐局少赢 {-self.gap_pp:.1f}%"

    @property
    def detail(self) -> str:
        return (
            f"相对各自的英雄平均胜率：{HIGH_LABEL} {self.high_delta_pp:+.1f}%（{self.high_games:,} 局），"
            f"{CASUAL_LABEL} {self.casual_delta_pp:+.1f}%（{self.casual_games:,} 局）"
        )


def _delta_and_var(champ: Champion | None, rec: Record | None) -> tuple[float, float, int] | None:
    if champ is None or rec is None or champ.games <= 0 or rec.games <= 0:
        return None
    p_ca = rec.wins / rec.games
    p_c = champ.wins / champ.games
    # 两项方差直接相加（实际正相关，这样算偏保守）
    var = p_ca * (1 - p_ca) / rec.games + p_c * (1 - p_c) / champ.games
    return p_ca - p_c, var, rec.games


class BandComparison:
    def __init__(
        self,
        high: tuple[dict[int, Champion], dict[int, dict[int, Record]]],
        casual: tuple[dict[int, Champion], dict[int, dict[int, Record]]],
        excluded: Iterable[int] = (),
        min_games: int = 300,
        min_z: float = 3.0,
        min_gap_pp: float = 2.0,
    ) -> None:
        self._high_champs, self._high_aug = high
        self._casual_champs, self._casual_aug = casual
        self.excluded = frozenset(int(a) for a in excluded)
        self.min_games = min_games
        self.min_z = min_z
        self.min_gap_pp = min_gap_pp
        self._cache: dict[int, dict[int, BandGap]] = {}

    @classmethod
    def load(cls, directory: str | Path, excluded: Iterable[int] = (), **kwargs) -> "BandComparison | None":
        """从数据目录读前 5% 和娱乐局两个分段；缺任何一个返回 None。"""
        high = read_band_records(directory, HIGH_BAND)
        casual = read_band_records(directory, CASUAL_BAND)
        if high is None or casual is None:
            aramkit_pair = read_aramkit_band_records(directory)
            if aramkit_pair is None:
                return None
            high, casual = aramkit_pair
        return cls(high, casual, excluded=excluded, **kwargs)

    def compute(self, champion_id: int, augment_id: int) -> BandGap | None:
        """不做显著性过滤的原始分段差（两边都有记录才有）。"""
        cid, aid = int(champion_id), int(augment_id)
        h = _delta_and_var(self._high_champs.get(cid), self._high_aug.get(cid, {}).get(aid))
        c = _delta_and_var(self._casual_champs.get(cid), self._casual_aug.get(cid, {}).get(aid))
        if h is None or c is None:
            return None
        (dh, vh, gh), (dc, vc, gc) = h, c
        se = math.sqrt(vh + vc)
        z = (dh - dc) / se if se > 0 else 0.0
        return BandGap(cid, aid, dh * 100.0, dc * 100.0, gh, gc, z)

    def is_significant(self, gap: BandGap) -> bool:
        return (
            gap.augment_id not in self.excluded
            and gap.high_games >= self.min_games
            and gap.casual_games >= self.min_games
            and abs(gap.z) >= self.min_z
            and abs(gap.gap_pp) >= self.min_gap_pp
        )

    def _champion_gaps(self, champion_id: int) -> dict[int, BandGap]:
        cid = int(champion_id)
        cached = self._cache.get(cid)
        if cached is None:
            cached = {}
            common = set(self._high_aug.get(cid, {})) & set(self._casual_aug.get(cid, {}))
            for aid in common:
                gap = self.compute(cid, aid)
                if gap is not None and self.is_significant(gap):
                    cached[aid] = gap
            self._cache[cid] = cached
        return cached

    def get(self, champion_id: int, augment_id: int) -> BandGap | None:
        """只返回明显超出随机波动的分段差，否则 None。"""
        return self._champion_gaps(champion_id).get(int(augment_id))

    def for_champion(self, champion_id: int) -> list[BandGap]:
        """本英雄所有明显的分段差，差距大的在前。"""
        return sorted(self._champion_gaps(champion_id).values(), key=lambda g: abs(g.gap_pp), reverse=True)
