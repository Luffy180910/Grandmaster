"""一局里的四次选海克斯（轮次）：每轮会出哪些卡、各稀有度的概率与完整序列条件分布、稀有度之间差多少。

开局（3 级）一次，之后到 7、11、15 级各一次。数字来自 16.23、16.24 两个版本的国服统计：

- **哪几轮会出**：按每张海克斯在各轮被选的人次推出来，某一轮占不到它总人次的 4% 就算不出（基本都是 0）。
  两个版本结果相同，也和 ARAMKit（aramkit.cn）分阶段的选取率一致。没列出的海克斯四轮都会出；
  若数据集自带 ``augment_stages`` 则优先用数据里的精确轮次表（``stageAgnostic`` 条目视为四轮均可出）。
- **稀有度概率与 81 条完整序列**：引用自 ARAMKit 16.24（5,590 万完整四轮局统计）。
  稀有度不满足一阶马尔可夫性——前面的轮次有额外影响（例如第 2、3 轮都是黄金时，第 4 轮出棱彩的概率，
  在第 1 轮是白银时为 36.4%，在是棱彩时只有 17.1%）。已知完整历史前缀时直接按 81 条序列算条件概率。
- **稀有度差距**：正常一轮里十个人的稀有度都一样，所以各稀有度的平均胜率都是 50%，胜率本身看不出谁更强。
  「质变」类海克斯会把一张低档卡换成随机一张高档卡，用它把两档放到同一局里比，得到的是一个范围
  （取决于「质变」从哪些卡里抽，没有公开资料），这里取中间值，黄金不低于白银。
  只在几张卡稀有度混着给时使用。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

RARITIES = ("silver", "gold", "prismatic")
_CODE = {"silver": "s", "gold": "g", "prismatic": "p"}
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

_SHARE = {  # 每轮出白银、黄金、棱彩的边缘概率（ARAMKit 16.24）
    1: (0.1149, 0.6070, 0.2781),
    2: (0.2966, 0.4461, 0.2573),
    3: (0.2977, 0.4440, 0.2583),
    4: (0.3022, 0.4505, 0.2473),
}
_TRANSITIONS: dict[str, dict[str, tuple[float, float, float]]] = {
    # 仅在缺少更早轮次历史时作为降级使用；已知完整前缀时优先用 _SEQUENCES
    "1-2": {
        "silver": (0.0274, 0.5702, 0.4024),
        "gold": (0.3336, 0.4034, 0.2630),
        "prismatic": (0.3261, 0.4882, 0.1857),
    },
    "2-3": {
        "silver": (0.2712, 0.4227, 0.3061),
        "gold": (0.2839, 0.4365, 0.2796),
        "prismatic": (0.3517, 0.4812, 0.1671),
    },
    "3-4": {
        "silver": (0.3149, 0.4002, 0.2849),
        "gold": (0.2680, 0.4706, 0.2615),
        "prismatic": (0.3466, 0.4732, 0.1802),
    },
}
_SEQUENCES: dict[str, int] = {
    # 81 条完整 4 轮稀有度序列（s=白银, g=黄金, p=棱彩，ARAMKit 16.24 实测样本量）
    "gggg": 2423674, "gggp": 2007443, "gggs": 1301049,
    "ggpg": 2131887, "ggpp": 786135, "ggps": 1456890,
    "ggsg": 1289239, "ggsp": 1368332, "ggss": 911160,
    "gpgg": 2279967, "gpgp": 677975, "gpgs": 1387805,
    "gppg": 715970, "gppp": 253372, "gpps": 541904,
    "gpsg": 1384916, "gpsp": 507341, "gpss": 1202129,
    "gsgg": 1865632, "gsgp": 1834561, "gsgs": 819335,
    "gspg": 1943870, "gspp": 799179, "gsps": 1442755,
    "gssg": 802323, "gssp": 1341635, "gsss": 444486,
    "pggg": 1920003, "pggp": 628589, "pggs": 1128679,
    "pgpg": 660351, "pgpp": 239345, "pgps": 497229,
    "pgsg": 1122768, "pgsp": 465531, "pgss": 963176,
    "ppgg": 707512, "ppgp": 205406, "ppgs": 474382,
    "pppg": 213656, "pppp": 76224, "ppps": 165395,
    "ppsg": 473165, "ppsp": 155407, "ppss": 420926,
    "psgg": 1215994, "psgp": 392755, "psgs": 801930,
    "pspg": 413176, "pspp": 150265, "psps": 324026,
    "pssg": 793733, "pssp": 302100, "psss": 687304,
    "sggg": 640670, "sggp": 545782, "sggs": 314615,
    "sgpg": 574552, "sgpp": 232582, "sgps": 431838,
    "sgsg": 309821, "sgsp": 401425, "sgss": 194871,
    "spgg": 620064, "spgp": 201036, "spgs": 409526,
    "sppg": 210410, "sppp": 76250, "spps": 166332,
    "spsg": 406637, "spsp": 154946, "spss": 351713,
    "ssgg": 28435, "ssgp": 8176, "ssgs": 25943,
    "sspg": 7530, "sspp": 2790, "ssps": 7131,
    "sssg": 24729, "sssp": 7220, "ssss": 22275,
}
_EDGE_PP = {  # 和同样 Δ 的白银相比，黄金、棱彩实际多几个百分点
    1: (0.0, 1.7, 3.5),
    2: (0.0, 0.7, 1.9),
    3: (0.0, 0.0, 1.1),
    4: (0.0, 0.0, 0.8),
}


def appears(
    augment_id: int,
    round_no: int | None,
    augment_stages: Mapping[int, tuple[int, ...]] | None = None,
) -> bool:
    """这一轮会不会出这张海克斯。不知道第几轮或未限定轮次（含 stageAgnostic）时当作会。"""
    if round_no is None:
        return True
    aid = int(augment_id)
    if augment_stages and aid in augment_stages:
        allowed = augment_stages[aid]
        return not allowed or round_no in allowed
    return round_no in _ROUNDS_OF.get(aid, ROUNDS)


def earned_rounds(level: int) -> int:
    """到这个等级一共能选几次。"""
    return max(1, sum(level >= x for x in ROUND_LEVELS))


def _from_sequences(
    round_no: int,
    prev_rarities: Sequence[str],
    sequences: Mapping[str, int],
) -> dict[str, float] | None:
    if len(prev_rarities) != round_no - 1 or not all(r in _CODE for r in prev_rarities):
        return None
    prefix = "".join(_CODE[r] for r in prev_rarities)
    counts = dict.fromkeys(RARITIES, 0)
    idx = round_no - 1
    for seq, n in sequences.items():
        if len(seq) == 4 and seq.startswith(prefix):
            for r, c in _CODE.items():
                if seq[idx] == c:
                    counts[r] += n
                    break
    total = sum(counts.values())
    if total <= 0:
        return None
    return {r: counts[r] / total for r in RARITIES}


def rarity_share(
    round_no: int | None,
    prev_rarity: str | None = None,
    transitions: Mapping[str, Mapping[str, Mapping[str, float]]] | None = None,
    prev_rarities: Sequence[str] | None = None,
    sequences: Mapping[str, int] | None = None,
) -> dict[str, float]:
    """返回该轮各稀有度的出现概率。

    已知前面完整轮次的稀有度 ``prev_rarities`` 时，直接用 81 条完整序列算条件概率；
    只有上一轮 ``prev_rarity`` 时降级为相邻轮次转移概率；都没有时返回边缘概率。
    """
    if round_no in (2, 3, 4) and prev_rarities:
        exact = _from_sequences(round_no, prev_rarities, sequences or _SEQUENCES)
        if exact is not None:
            return exact
        if not prev_rarity:
            prev_rarity = prev_rarities[-1]
    if round_no in (2, 3, 4) and prev_rarity in RARITIES:
        edge = f"{round_no - 1}-{round_no}"
        if transitions and edge in transitions and prev_rarity in transitions[edge]:
            row = transitions[edge][prev_rarity]
            return {r: float(row.get(r, 0.0)) for r in RARITIES}
        if edge in _TRANSITIONS and prev_rarity in _TRANSITIONS[edge]:
            return dict(zip(RARITIES, _TRANSITIONS[edge][prev_rarity]))
    return dict(zip(RARITIES, _pick(_SHARE, round_no)))


def rarity_edge(round_no: int | None) -> dict[str, float]:
    """稀有度混着给时，各稀有度要多算多少（比例，不是百分点）。"""
    return {r: v / 100.0 for r, v in zip(RARITIES, _pick(_EDGE_PP, round_no))}


def _pick(table: dict[int, tuple[float, ...]], round_no: int | None) -> tuple[float, ...]:
    """不知道第几轮时取四轮平均。"""
    if round_no in table:
        return table[round_no]
    return tuple(sum(col) / len(table) for col in zip(*table.values()))


def fit_round(
    estimate: int,
    augment_ids: Iterable[int],
    earned: int | None = None,
    augment_stages: Mapping[int, tuple[int, ...]] | None = None,
) -> int:
    """用屏幕上的卡校正轮次：出现「男爵之手」一定是第 4 轮，出现「命运之武器」一定是前两轮。"""
    ids = list(augment_ids)
    possible = [
        r
        for r in ROUNDS
        if r <= (earned or ROUNDS[-1]) and all(appears(a, r, augment_stages=augment_stages) for a in ids)
    ]
    return min(possible, key=lambda r: (abs(r - estimate), -r)) if possible else estimate
