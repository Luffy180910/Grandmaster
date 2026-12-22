"""一局里的四次选海克斯（轮次）：每轮会出哪些卡、各稀有度的概率、稀有度之间差多少。

开局（3 级）一次，之后到 7、11、15 级各一次。数字来自 16.23、16.24 两个版本的国服统计：

- **哪几轮会出**：按每张海克斯在各轮被选的人次推出来，某一轮占不到它总人次的 4% 就算不出（基本都是 0）。
  两个版本结果相同，也和 ARAMKit（aramkit.cn）分阶段的选取率一致。没列出的海克斯四轮都会出。
- **稀有度概率**：引用自 ARAMKit 的「海克斯概率」页（16.24，数据截至 2026-12-20）。
- **稀有度差距**：正常一轮里十个人的稀有度都一样，所以各稀有度的平均胜率都是 50%，胜率本身看不出谁更强。
  「质变」类海克斯会把一张低档卡换成随机一张高档卡，用它把两档放到同一局里比，得到的是一个范围
  （取决于「质变」从哪些卡里抽，没有公开资料），这里取中间值，黄金不低于白银。
  只在几张卡稀有度混着给时使用。
"""

from __future__ import annotations

from collections.abc import Iterable

RARITIES = ("silver", "gold", "prismatic")
ROUNDS = (1, 2, 3, 4)
ROUND_LEVELS = (3, 7, 11, 15)  # 到这个等级就能选第几次；要等阵亡或在泉水里才会弹出来

_APPEARS: dict[tuple[int, ...], tuple[int, ...]] = {
    # 有始有终 钢化你心 海牛阿福的勇士 沃格勒特的巫师帽 叠角龙 夺金 艾卡西亚的陷落 吞噬灵魂 无限循环往复 超凡邪恶
    # 多重射击 牙仙子 急速之追求 高压锅 狙神飞星 威能之追求 升级：贪欲九头蛇 终极九头蛇 升级：焚天 伤不过三
    # 翻倍时间 弹跳蜜蜂 热舞怪兽 命运之武器 王冠之重
    (1, 2): (1038, 1152, 1154, 1156, 1204, 1335, 1361, 1375, 1388, 1390, 2055, 2083, 2100, 2102, 2103, 2116, 2140,
             2141, 2143, 3016, 3036, 3048, 3053, 3081, 3132),
    # 升级：中娅、献祭、收集者、无尽之刃、花晓之剑、耀光
    (1, 2, 3): (1318, 1319, 1320, 1336, 1379, 1996),
    (2, 3): (1402,),  # 属性叠属性叠属性！
    # 闪光弹 尊我为王 闪闪现现 捐赠 属性叠属性！ 属性！ 升级：死亡之舞
    (2, 3, 4): (1187, 1337, 1348, 1384, 1403, 1404, 2157),
    (3, 4): (1103, 1150, 1151),  # 面包和黄油、果酱、奶酪
    (4,): (1389,),  # 男爵之手
}
_ROUNDS_OF = {aid: rounds for rounds, ids in _APPEARS.items() for aid in ids}

_SHARE = {  # 每轮出白银、黄金、棱彩的概率
    1: (0.115, 0.607, 0.278),
    2: (0.297, 0.446, 0.257),
    3: (0.298, 0.444, 0.258),
    4: (0.302, 0.450, 0.247),
}
_EDGE_PP = {  # 和同样 Δ 的白银相比，黄金、棱彩实际多几个百分点
    1: (0.0, 1.7, 3.5),
    2: (0.0, 0.7, 1.9),
    3: (0.0, 0.0, 1.1),
    4: (0.0, 0.0, 0.8),
}


def appears(augment_id: int, round_no: int | None) -> bool:
    """这一轮会不会出这张海克斯。不知道第几轮时当作会。"""
    return round_no is None or round_no in _ROUNDS_OF.get(int(augment_id), ROUNDS)


def earned_rounds(level: int) -> int:
    """到这个等级一共能选几次。"""
    return max(1, sum(level >= x for x in ROUND_LEVELS))


def rarity_share(round_no: int | None) -> dict[str, float]:
    return dict(zip(RARITIES, _pick(_SHARE, round_no)))


def rarity_edge(round_no: int | None) -> dict[str, float]:
    """稀有度混着给时，各稀有度要多算多少（比例，不是百分点）。"""
    return {r: v / 100.0 for r, v in zip(RARITIES, _pick(_EDGE_PP, round_no))}


def _pick(table: dict[int, tuple[float, ...]], round_no: int | None) -> tuple[float, ...]:
    """不知道第几轮时取四轮平均。"""
    if round_no in table:
        return table[round_no]
    return tuple(sum(col) / len(table) for col in zip(*table.values()))


def fit_round(estimate: int, augment_ids: Iterable[int], earned: int | None = None) -> int:
    """用屏幕上的卡校正轮次：出现「男爵之手」一定是第 4 轮，出现「命运之武器」一定是前两轮。"""
    ids = list(augment_ids)
    possible = [r for r in ROUNDS if r <= (earned or ROUNDS[-1]) and all(appears(a, r) for a in ids)]
    return min(possible, key=lambda r: (abs(r - estimate), -r)) if possible else estimate
