"""量出平时大家在海斗里打成什么样，写成 ``src/grandmaster/engine/aram/usual.py``，给赛后小结用。

用法：python tools/measure_usual.py <aramhex-data> <YugoTracker> <mayhem-tracker> [--write]

后两个是公开了对局数字的仓库（github.com/Kytope/YugoTracker、github.com/proto123-hub/mayhem-tracker），先各克隆一份。
只拿来算平均数，对局和玩家名字都不提交。英雄大改、出了新英雄以后可以重新量一次；没量过的英雄按同类出装的平均算，也能用。

不加 --write 时只检查：用现在的数字给这些对局评一遍，写出各类出装、各个英雄被评成 C 和坑的比例。差得太多说明哪里偏心了。
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import fmean, median, quantiles, stdev
from typing import Iterator, Sequence

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

from grandmaster.data.aram import Dataset
from grandmaster.data.aram.post_game import Battle, Fighter
from grandmaster.engine.aram import post_game as engine

FIGHTS = engine.FIGHTS
ROUNDS = 4  # 英雄的特点和一局的中间水平互相影响，来回算几遍就稳了


# ---------------------------------------------------------------------- 两个仓库的对局
def yugo(root: Path) -> Iterator[tuple[bool, list[tuple]]]:
    for g in json.loads((root / "public/data/matches.json").read_text(encoding="utf-8"))["matches"]:
        if not g["remake"] and g["duration"] >= 360 and g["queue"] == 2400:
            yield [(p["win"], p["champId"], p["k"], p["d"], p["a"], p["dmg"], p["taken"], p["mitigated"], p["heal"], p["cc"],
                    p["items"]) for p in g["participants"]]


def tracker(root: Path) -> Iterator[tuple[bool, list[tuple]]]:
    page = (root / "index.html").read_text(encoding="utf-8")
    start = "const LOOKUP = "
    for g in json.JSONDecoder().raw_decode(page[page.index(start) + len(start):])[0]["games"].values():
        if float(g["m"]) >= 6:
            yield [(p["w"], p["c"], p["k"], p["d"], p["a"], p["dmg"], p["tk"], p["mt"], p["hl"], p["cc"], p["it"]) for p in g["p"]]


def battles(*games: Iterator) -> list[Battle]:
    """都从赢的那边看。"""
    out = []
    for people in (g for source in games for g in source):
        if len(people) == 10 and sum(bool(p[0]) for p in people) == 5:
            first = next(i for i, p in enumerate(people) if p[0])
            out.append(Battle(len(out) + 1, True, tuple(
                Fighter(champ, bool(won), i == first, k, d, a, damage, taken, blocked, heal, control, tuple(x for x in items if x))
                for i, (won, champ, k, d, a, damage, taken, blocked, heal, control, items) in enumerate(people))))
    return out


# ---------------------------------------------------------------------- 量
def fit(rows: Sequence[Sequence[float]], ys: Sequence[float]) -> list[float]:
    """最小二乘。"""
    n = len(rows[0])
    grid = [[sum(r[i] * r[j] for r in rows) for j in range(n)] + [sum(r[i] * y for r, y in zip(rows, ys))] for i in range(n)]
    for i in range(n):
        top = grid[i] = [v / grid[i][i] for v in grid[i]]
        for j in range(n):
            if j != i:
                grid[j] = [v - grid[j][i] * t for v, t in zip(grid[j], top)]
    return [row[-1] for row in grid]


def from_middle(values: list[float]) -> list[float]:
    """每个人比这一局十个人的中间值高多少。"""
    out = []
    for i in range(0, len(values), 10):
        middle = median(values[i:i + 10])
        out += [v - middle for v in values[i:i + 10]]
    return out


def by_champion(values: list[float], champions: list[int]) -> dict[int, float]:
    """每个英雄比同类高多少。人数少的往 0 收，免得把运气当成英雄的特点。"""
    groups = defaultdict(list)
    for v, c in zip(values, champions):
        groups[c].append(max(-1.5, min(1.5, v)))
    means = {c: fmean(v) for c, v in groups.items()}
    noise = fmean((v - means[c]) ** 2 for c, vs in groups.items() for v in vs)
    many = [c for c, v in groups.items() if len(v) >= 20]
    real = max(1e-5, stdev(means[c] for c in many) ** 2 - fmean(noise / len(groups[c]) for c in many))
    return {c: means[c] * real / (real + noise / len(v)) for c, v in groups.items()}


def without_hero(values: list[float], champions: list[int], hero: dict[int, float], middle: float | None) -> list[float]:
    """去掉英雄自己的影响以后还剩多少。middle：从多少算起，空的是从这些数的中间算起。"""
    rest = [v - hero.get(c, 0.0) for v, c in zip(values, champions)]
    return from_middle(rest) if middle is None else [v - middle for v in rest]


def measure(games: list[Battle], ds: Dataset) -> str:
    people = [f for b in games for f in b.fighters]
    champions = [f.champion for f in people]
    kinds = [(1.0, front, front ** 2, helper) for front, helper in (engine.build_kind(f.items, ds.items) for f in people)]
    values = [(*v, j) for b in games for v, j in zip(engine.amounts(b), engine.joined(b))]
    build, spread, own, fights = [], [], [], 0.0
    for m in engine.MEASURES:
        column = [v[m] for v in values]
        base = fit(kinds, column if m == FIGHTS else from_middle(column))
        if m == FIGHTS:
            fights = base[0]
        build.append(base[1:])
        left = [v - sum(k * b for k, b in zip(kind[1:], base[1:])) for v, kind in zip(column, kinds)]
        middle = fights if m == FIGHTS else None
        table: dict[int, float] = {}
        for _ in range(ROUNDS):
            rest = without_hero(left, champions, table, middle)
            table = by_champion([v + table.get(c, 0.0) for v, c in zip(rest, champions)], champions)
        own.append(table)
        cuts = quantiles(without_hero(left, champions, table, middle), n=100)  # 去掉出装和英雄的影响以后，平常还会上下差多少
        spread.append((cuts[83] - cuts[15]) / 2)
    lines = [f'''"""平时大家在海斗里打成什么样：什么样的出装、哪个英雄，伤害、扛伤害、阵亡、治疗、控制、参团比一般人高多少。

由 ``tools/measure_usual.py`` 量出来，不要手改。用了 {len(games)} 局公开的海斗对局（韩服和拉美服，2026-12），只留平均数。
前五项是比值取对数，参团是参与了本队几成击杀。
"""

# 出装的影响：钱有几成花在防御上、它的平方、是不是帮队友的，各乘多少''', "BY_BUILD = ("]
    lines += ["    (" + ", ".join(f"{x:.2f}" for x in row) + ")," for row in build]
    lines += [")", f"SPREAD = ({', '.join(f'{x:.3f}' for x in spread)})  # 平常上下波动多少",
              f"FIGHTS_USUAL = {fights:.3f}  # 出全输出装的人平时参与几成击杀", "", "# 英雄自己的特点，百分之几", "BY_CHAMPION = {"]
    for c in sorted(set(champions)):
        name = ds.champions[c].name if c in ds.champions else "新英雄"
        lines.append(f"    {c}: ({', '.join(str(round(100 * own[m][c])) for m in engine.MEASURES)}),  # {name}")
    return "\n".join([*lines, "}", ""])


# ---------------------------------------------------------------------- 检查有没有偏心
def check(games: list[Battle], ds: Dataset) -> None:
    raw = [sum(part) for b in games for part in engine.parts(b, ds.items)]
    print(f"加权以后平均 {fmean(raw):.3f}（ZERO），波动 {stdev(raw):.3f}")
    reviews = [r for b in games if (r := engine.review(b, ds.items)) is not None]
    grades = [g for r in reviews for g in r.grades]
    better = [fmean(g.score for g in r.side(True)) > fmean(g.score for g in r.side(False)) for r in reviews]
    print(f"{len(reviews)} 局：平均 {fmean(g.score for g in grades):.2f} 分，波动 {stdev(g.score for g in grades):.2f}；"
          f"平均分高的一方赢了 {fmean(better):.1%}")
    for name, marks in (("赢的一方有 C", ("carry",)), ("输的一方有人尽力", ("brave",)), ("输的一方有人坑", ("weak",)),
                        ("赢的一方有人躺赢", ("lucky",)), ("有人坑或躺赢", ("weak", "lucky"))):
        print(f"  {name} {fmean(bool(r.marked(*marks)) for r in reviews):.0%}")
    kinds, heroes = defaultdict(Counter), defaultdict(Counter)
    for g in grades:
        front, helper = engine.build_kind(g.fighter.items, ds.items)
        kind = "帮队友" if helper >= 0.6 else "扛伤害" if front >= 0.6 else "半肉" if front >= 0.25 else "打伤害"
        for count in (kinds[kind], heroes[g.fighter.champion]):
            count.update(n=1, high=g.mark in ("carry", "brave"), low=g.mark in ("weak", "lucky"))
    for kind, c in kinds.items():
        print(f"  {kind}：{c['n']} 人，C 和尽力 {c['high'] / c['n']:.0%}，坑和躺赢 {c['low'] / c['n']:.0%}")
    for key, title in (("high", "最常评成 C 或尽力"), ("low", "最常评成坑或躺赢")):
        top = sorted((c for c in heroes if heroes[c]["n"] >= 30), key=lambda c: -heroes[c][key] / heroes[c]["n"])[:6]
        print(f"  {title}：" + "，".join(f"{ds.champion_name(c)} {heroes[c][key] / heroes[c]['n']:.0%}" for c in top))


def main() -> None:
    data, first, second = (Path(p) for p in sys.argv[1:4])
    ds = Dataset.load(data / json.loads((data / "latest.json").read_text(encoding="utf-8-sig"))["path"])
    games = battles(yugo(first), tracker(second))
    if "--write" in sys.argv:
        (SRC / "grandmaster/engine/aram/usual.py").write_text(measure(games, ds), encoding="utf-8")
    else:
        check(games, ds)


if __name__ == "__main__":
    main()
