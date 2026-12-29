"""云顶的命令行：``grandmaster tft update``、``units``、``show 阿狸``、``comps``、``items``、``items 阿狸``。"""

from __future__ import annotations

import argparse
from pathlib import Path

from grandmaster.app.cli_tft_client import cmd_client, cmd_screen
from grandmaster.app.cli_tft_pos import cmd_pos as _cmd_pos
from grandmaster.app.cli_tft_vision import cmd_board as _cmd_board
from grandmaster.app.cli_tft_vision import cmd_vision_learn, cmd_vision_status
from grandmaster.config import Settings
from grandmaster.data.bundled import bundled_tft_dir
from grandmaster.data.tft import AUGMENT_TIERS, ITEM_KINDS, Catalog, Item, TftDataError, TftSource, Trait, Unit
from grandmaster.data.tft.local import load_local
from grandmaster.data.tft.source import ATTRIBUTION
from grandmaster.data.tft.stats import RANKS, StatsFormatError, TftStats
from grandmaster.data.tft.stats_source import ByRank, StatsSource, StatsUnavailable
from grandmaster.engine.tft.battle_sim import SimUnavailable, board_from_units, predict_battle
from grandmaster.engine.tft.comps import rank_items, rate_builds, rate_comps, rate_items
from grandmaster.engine.tft.roll_odds import DEFAULT_POOL_KINDS, RollQuery, analyze_roll, catalog_pool_kinds


def _root(args, settings: Settings) -> Path:
    return Path(args.dir) if args.dir else settings.resolved_data_dir() / "tft"


def _local(args, settings: Settings) -> tuple[Catalog | None, ByRank]:
    """没有指定目录时，安装包自带的也看。"""
    return load_local([None if args.dir else bundled_tft_dir(), _root(args, settings)])


def _stats(args, settings: Settings, catalog: Catalog) -> TftStats:
    try:
        by_rank = _local(args, settings)[1] or StatsSource(_root(args, settings) / "stats").sync(catalog)
    except (StatsUnavailable, StatsFormatError) as exc:
        raise SystemExit(f"没有统计数据：{exc}") from exc
    if args.rank not in by_rank:
        raise SystemExit(f"没有{RANKS[args.rank]}的数据，现在有：{'、'.join(RANKS[r] for r in by_rank)}")
    return by_rank[args.rank]


def _catalog(args, settings: Settings) -> Catalog:
    catalog = _local(args, settings)[0]
    if catalog is None:
        print("本地没有云顶资料，正在下载…", flush=True)
        try:
            catalog = TftSource(_root(args, settings)).sync().catalog
        except TftDataError as exc:
            raise SystemExit(f"下载失败：{exc}") from exc
    return catalog


def _count(values, labels: dict[int, str]) -> str:
    values = list(values)
    return "、".join(f"{label} {n}" for k, label in labels.items() if (n := values.count(k)))


def cmd_update(args, settings: Settings) -> int:
    try:
        result = TftSource(_root(args, settings)).sync()
    except TftDataError as exc:
        print(f"更新失败：{exc}")
        return 1
    c = result.catalog
    print(("已更新：" if result.changed else "已是最新：") + c.describe())
    costs = sorted({u.cost for u in c.units.values()})
    print("  弈子：" + "、".join(f"{k} 费 {sum(u.cost == k for u in c.units.values())}" for k in costs))
    print("  装备：" + _count((i.kind for i in c.items.values()), ITEM_KINDS))
    print("  强化符文：" + _count((a.tier for a in c.augments.values()), AUGMENT_TIERS))
    aliases = [f"{a.name} / {a.aka}" for a in c.augments.values() if a.aka]
    print(f"  有别名的强化符文：{len(aliases)} 个" + ("（" + "、".join(aliases[:60]) + "）" if aliases else ""))
    for w in c.warnings:
        print("  注意：" + w)
    try:
        for s in StatsSource(_root(args, settings) / "stats").sync(c).values():
            print(f"统计：{s.describe()}（{len(s.comps)} 套阵容、{len(s.units)} 个弈子）")
    except (StatsUnavailable, StatsFormatError) as exc:
        print(f"统计没有更新：{exc}")
    print(f"目录：{result.directory}\n{ATTRIBUTION}")
    return 0


def _names(catalog: Catalog, trait_ids) -> str:
    return "、".join(t.name if (t := catalog.trait(i)) else i for i in trait_ids)


def cmd_units(args, settings: Settings) -> int:
    c = _catalog(args, settings)
    for u in sorted(c.units.values(), key=lambda u: (u.cost, u.name)):
        if args.cost in (None, u.cost):
            print(f"{u.cost} 费  {u.name:<6} {u.role:<5} {_names(c, u.traits)}")
    return 0


def _indented(text: str, spaces: int = 2) -> str:
    return text.replace("\n", "\n" + " " * spaces)


def _show_unit(c: Catalog, u: Unit) -> None:
    s = u.stats
    health, attack = (" / ".join(f"{v:g}" for v in values) for values in (s.health, s.attack))  # 一到三星
    print(f"{u.name}（{u.cost} 费，{u.role}）  {_names(c, u.traits)}")
    print(f"  生命 {health}  攻击 {attack}  攻速 {s.attack_speed:g}  射程 {s.attack_range}"
          f"  护甲 {s.armor:g}  魔抗 {s.magic_resist:g}  法力 {s.mana_start:g} / {s.mana_max:g}")
    print(f"  {u.skill}：" + _indented(u.skill_text, 4))


def _show_trait(c: Catalog, t: Trait) -> None:
    print(f"{t.name}（{'单人羁绊' if t.unique else '羁绊'}）\n  " + _indented(t.text))
    for lv in t.levels:
        print(f"  {lv.count} 人：{lv.text}")
    members = sorted((u for u in c.units.values() if t.id in u.traits), key=lambda u: u.cost)
    print("  弈子：" + "、".join(f"{u.name}({u.cost})" for u in members))


def _show_item(c: Catalog, i: Item) -> None:
    recipe = " + ".join(p.name for r in i.recipe if (p := c.item(r)))
    print(f"{i.name}（{i.kind_label}）" + (f"  {recipe}" if recipe else "") + "\n  " + _indented(i.text))


def cmd_show(args, settings: Settings) -> int:
    """按名字查弈子、羁绊、装备或强化符文。"""
    c = _catalog(args, settings)
    units = c.units_named(args.name)
    traits = [t for t in c.traits.values() if t.name == args.name]
    items = [i for i in c.items.values() if i.name == args.name]
    augments = [a for a in c.augments.values() if args.name in (a.name, a.aka)]
    if not (units or traits or items or augments):
        raise SystemExit(f"云顶资料里没有「{args.name}」")
    for u in units:
        _show_unit(c, u)
    for t in traits:
        _show_trait(c, t)
    for i in items:
        _show_item(c, i)
    for a in augments:
        print(f"{a.name}（{a.tier_label}强化符文）\n  " + _indented(a.text))
    return 0


def cmd_comps(args, settings: Settings) -> int:
    c = _catalog(args, settings)
    stats = _stats(args, settings, c)
    for r in rate_comps(stats, c)[: args.top]:
        p = r.comp.place
        print(f"[{r.tier}] {r.avg:.2f}±{r.margin:.2f}  前四 {p.top4:.0%}  {p.n:>6,} 局  {r.name}{'（赌三星）' if r.comp.reroll else ''}")
    print(stats.describe())
    return 0


def cmd_items(args, settings: Settings) -> int:
    c = _catalog(args, settings)
    stats = _stats(args, settings, c)
    if not args.name:
        for group, rows in rank_items(stats, c).items():
            print({"crafted": "成装", "emblem": "纹章和冠冕", "artifact": "神器", "radiant": "光明装备"}[group])
            for r in rows[: args.top]:
                p = r.record.place
                print(f"  [{r.tier}] {r.gain:+.2f} 名  平均 {p.avg:.2f}  {p.n:>7,} 局  {c.items[r.item].name}")
        print(stats.describe())
        return 0
    units = c.units_named(args.name)
    if not units:
        raise SystemExit(f"找不到弈子「{args.name}」")
    for u in units:
        record = stats.units.get(u.id)
        if record is None:
            print(f"{u.name}：没有统计数据")
            continue
        print(f"{u.name}：平均第 {record.place.avg:.2f} 名，{record.place.n:,} 局")
        for title, rows in (("成装", rate_items(record, c)), ("三件套", rate_builds(record, c))):
            for r in rows[: args.top]:
                names = " + ".join(c.items[i].name for i in r.items)
                print(f"  {title}  {r.gain:+.2f} 名  占 {r.share:.0%}  {names}")
    print(stats.describe())
    return 0


def cmd_sim(args, settings: Settings) -> int:
    """用 tft-sim 对两个盘面跑蒙特卡洛小局胜负预测。"""
    c = _catalog(args, settings)

    def resolve_board(spec: str):
        ids = []
        for raw in (p.strip() for p in spec.split(",") if p.strip()):
            found = c.unit(raw) or (c.units_named(raw)[0] if c.units_named(raw) else None)
            if found is None:
                raise SystemExit(f"找不到弈子「{raw}」")
            ids.append(found.id)
        return board_from_units(c, ids, star=args.star)

    try:
        res = predict_battle(c, resolve_board(args.a), resolve_board(args.b), stage=args.stage, runs=args.runs, seed=args.seed)
    except (SimUnavailable, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
    print(f"己方胜率 {res.win_rate:.1%}  敌方 {res.loss_rate:.1%}  平局 {res.draw_rate:.1%}  "
          f"（{res.runs:,} 局，{res.elapsed_ms:.1f} ms，平均 {res.avg_duration_s:.1f} 秒）")
    print(f"预计扣血：对敌 {res.expected_damage_to_b:.1f} / 对己 {res.expected_damage_to_a:.1f}")
    return 0


def cmd_pos(args, settings: Settings) -> int:
    """两阶段自动站位寻优（不传 --b 时自动对阵当前段位热门阵容池）。"""
    c = _catalog(args, settings)
    by_rank = _local(args, settings)[1]
    stats = by_rank.get(args.rank) or next(iter(by_rank.values()), None)
    return _cmd_pos(args, c, stats)


def cmd_board(args, settings: Settings) -> int:
    """离线识别一张云顶棋盘截图；双边都有弈子时自动跑蒙特卡洛预测胜率。"""
    c = _catalog(args, settings)
    by_rank = _local(args, settings)[1]
    stats = by_rank.get("master") or next(iter(by_rank.values()), None)
    return _cmd_board(args, settings, c, stats)


def cmd_vision(args, settings: Settings) -> int:
    c = _catalog(args, settings)
    if args.vision_cmd == "status":
        return cmd_vision_status(args, settings, c)
    by_rank = _local(args, settings)[1]
    stats = by_rank.get("master") or next(iter(by_rank.values()), None)
    return cmd_vision_learn(args, settings, c, stats)


def cmd_odds(args, settings: Settings) -> int:
    """精确计算云顶 D 牌数学期望、预算命中率、升级盈亏与同行博弈。"""
    kinds = catalog_pool_kinds(_local(args, settings)[0]) if args.season_pool else DEFAULT_POOL_KINDS
    a = analyze_roll(RollQuery(
        cost=args.cost, level=args.level, target=args.target, owned=args.owned,
        contested=args.contested, diluted=args.diluted, budget=args.budget, pool_kinds=kinds[args.cost],
    ))
    print(a.headline)
    print(a.advice)
    if a.exact_roll_gold is not None:
        print(f"卡池：目标剩 {a.remaining_target} 张 / 同费剩 {a.remaining_total} 张 | "
              f"精确期望 {a.exact_roll_gold:.1f}g（闭式 {a.closed_roll_gold:.1f}g），含买牌 {a.total_gold:.1f}g | "
              f"P50={a.p50_gold}g / P80={a.p80_gold}g / P90={a.p90_gold}g")
    for r in a.level_rows:
        g = f"{r.roll_gold:.1f}g" if r.roll_gold is not None else "无法凑齐"
        tot = f"{r.total_gold:.1f}g" if r.total_gold is not None else "—"
        mark = " *" if r.is_current else ""
        print(f"  {r.level}级 ({r.odds:4.0%})  纯D {g:>7}  升级+{r.upgrade_gold:<2d}g  合计 {tot:>7}{mark}")
    return 0


def add_parser(sub) -> None:
    p: argparse.ArgumentParser = sub.add_parser("tft", help="云顶之弈资料")
    p.add_argument("--dir", help="资料缓存目录（默认在程序数据目录的 tft 下）")
    tft = p.add_subparsers(dest="tft_cmd", required=True)
    tft.add_parser("update", help="下载 / 更新云顶资料").set_defaults(func=cmd_update)
    tft.add_parser("client", help="检查能不能连上云顶客户端、读到自己的战绩").set_defaults(func=cmd_client)
    s = tft.add_parser("screen", help="读一张游戏截图，看海克斯和自己的金币、等级、血量认得对不对")
    s.add_argument("image")
    s.set_defaults(func=lambda args, settings: cmd_screen(args, settings, _catalog(args, settings)))
    s = tft.add_parser("units", help="弈子列表")
    s.add_argument("--cost", type=int)
    s.set_defaults(func=cmd_units)
    s = tft.add_parser("show", help="按名字查弈子、羁绊、装备或强化符文")
    s.add_argument("name")
    s.set_defaults(func=cmd_show)
    s = tft.add_parser("comps", help="阵容排行（外服高分段的平均名次）")
    s.add_argument("--top", type=int, default=20)
    s.add_argument("--rank", choices=RANKS, default="master", help="段位：master 大师以上，gm 宗师以上，chal 王者")
    s.set_defaults(func=cmd_comps)
    s = tft.add_parser("items", help="全部装备的强度；给了弈子名字就看他带什么好")
    s.add_argument("name", nargs="?", default="")
    s.add_argument("--top", type=int, default=8)
    s.add_argument("--rank", choices=RANKS, default="master", help="段位，同 comps")
    s.set_defaults(func=cmd_items)
    s = tft.add_parser("sim", help="蒙特卡洛预测小局胜负（需安装 tft_sim）")
    s.add_argument("--a", required=True, help="己方弈子名或编号，逗号分隔，例如 阿狸,阿卡丽")
    s.add_argument("--b", required=True, help="敌方弈子名或编号，逗号分隔")
    s.add_argument("--star", type=int, default=2, choices=(1, 2, 3))
    s.add_argument("--stage", default="4-2")
    s.add_argument("--runs", type=int, default=1000)
    s.add_argument("--seed", type=int, default=42)
    s.set_defaults(func=cmd_sim)
    ps = tft.add_parser("pos", help="两阶段自动站位寻优（不传 --b 时对阵热门阵容池）")
    ps.add_argument("--a", required=True, help="己方弈子名或编号，逗号分隔")
    ps.add_argument("--b", default="", help="可选敌方弈子名或编号，逗号分隔")
    ps.add_argument("--star", type=int, default=2, choices=(1, 2, 3))
    ps.add_argument("--stage", default="4-2")
    ps.add_argument("--rank", choices=RANKS, default="master")
    ps.add_argument("--seed", type=int, default=1337)
    ps.add_argument("--heuristic-only", action="store_true", help="仅跑第一阶段启发式搜索，跳过蒙特卡洛终审")
    ps.set_defaults(func=cmd_pos)
    s = tft.add_parser("board", help="离线识别一张云顶棋盘截图并自动预测胜率")
    s.add_argument("image")
    s.add_argument("--icons", help="图标目录（默认用内置或缓存的图标目录）")
    s.add_argument("--runs", type=int, default=1000)
    s.set_defaults(func=cmd_board)
    v = tft.add_parser("vision", help="云顶棋盘 3D 视觉 Few-shot 样本库（查看状态、从录像批量抽库）")
    vsub = v.add_subparsers(dest="vision_cmd", required=True)
    vsub.add_parser("status", help="查看视觉模型和当前赛季样本库").set_defaults(func=cmd_vision)
    vl = vsub.add_parser("learn", help="从对局录像（.mp4）或截图目录批量抽取高置信 3D 弈子样本")
    vl.add_argument("source", help="录像文件或截图目录")
    vl.add_argument("--fps", type=float, default=0.5, help="录像抽帧频率（默认每 2 秒 1 帧）")
    vl.add_argument("--icons", help="图标目录")
    vl.add_argument("--out", help="输出样本库 .npz 路径（默认写入当前赛季用户样本库）")
    vl.add_argument("--reset", action="store_true", help="抽库前清空已有用户样本")
    vl.set_defaults(func=cmd_vision)
    o = tft.add_parser("odds", help="精确计算 D 牌数学期望、命中率与升级/同行博弈")
    o.add_argument("--cost", type=int, default=4, choices=(1, 2, 3, 4, 5))
    o.add_argument("--level", type=int, default=8, choices=(4, 5, 6, 7, 8, 9, 10))
    o.add_argument("--target", type=int, default=3, help="目标总张数（1=一星，3=两星，9=三星）")
    o.add_argument("--owned", type=int, default=0, help="已持有张数")
    o.add_argument("--contested", type=int, default=0, help="同行已拿走张数")
    o.add_argument("--diluted", type=int, default=30, help="其他同费非目标卡已抽走张数")
    o.add_argument("--budget", type=int, default=50, help="纯 D 牌预算金币")
    o.add_argument("--season-pool", action="store_true", help="按当前赛季资料实际弈子种类数计算")
    o.set_defaults(func=cmd_odds)
