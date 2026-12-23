"""云顶的命令行：``hexaram tft update``、``units``、``show 阿狸``、``lineups``、``comps``、``items 阿狸``。"""

from __future__ import annotations

import argparse
from pathlib import Path

from hexaram.config import Settings
from hexaram.data.tft import AUGMENT_TIERS, ITEM_KINDS, Catalog, Lineup, TftDataError, TftSource, Unit
from hexaram.data.tft.source import ATTRIBUTION
from hexaram.data.tft.stats import SOURCE_LABELS, TftStats
from hexaram.data.tft.stats_source import StatsSource, choose
from hexaram.engine.tft import rate_builds, rate_comps, rate_items


def _root(args, settings: Settings) -> Path:
    return Path(args.dir) if args.dir else settings.resolved_data_dir() / "tft"


def _source(args, settings: Settings) -> TftSource:
    return TftSource(_root(args, settings))


def _stats(args, settings: Settings, catalog: Catalog) -> TftStats:
    source = StatsSource(_root(args, settings) / "stats")
    prefer = args.source or settings.tft_stats_source
    stats = choose(source.load_all(catalog), catalog, prefer)
    if stats is None:
        got, errors = source.sync(catalog)
        stats = choose(got, catalog, prefer)
        if stats is None:
            raise SystemExit("没有统计数据：\n" + "\n".join(errors.values()))
    return stats


def _catalog(args, settings: Settings) -> Catalog:
    source = _source(args, settings)
    catalog = source.load()
    if catalog is None:
        print("本地没有云顶资料，正在下载…", flush=True)
        try:
            catalog = source.sync().catalog
        except TftDataError as exc:
            raise SystemExit(f"下载失败：{exc}") from exc
    return catalog


def _count(values, labels: dict[int, str]) -> str:
    values = list(values)
    return "、".join(f"{label} {n}" for k, label in labels.items() if (n := values.count(k)))


def cmd_update(args, settings: Settings) -> int:
    try:
        result = _source(args, settings).sync()
    except TftDataError as exc:
        print(f"更新失败：{exc}")
        return 1
    c = result.catalog
    print(("已更新：" if result.changed else "已是最新：") + c.describe())
    costs = sorted({u.cost for u in c.units.values()})
    print("  弈子：" + "、".join(f"{k} 费 {sum(u.cost == k for u in c.units.values())}" for k in costs))
    print("  装备：" + _count((i.kind for i in c.items.values()), ITEM_KINDS))
    print("  强化符文：" + _count((a.tier for a in c.augments.values()), AUGMENT_TIERS))
    for w in c.warnings:
        print("  注意：" + w)
    got, errors = StatsSource(_root(args, settings) / "stats").sync(c)
    used = choose(got, c, settings.tft_stats_source)
    for name, s in got.items():
        note = "，连不上，用的是缓存" if name in errors else ""
        print(f"统计：{s.describe()}（{len(s.comps)} 套阵容、{len(s.units)} 个弈子{note}）" + ("  ← 正在用" if s is used else ""))
    for name in errors.keys() - got.keys():
        print(f"统计：{SOURCE_LABELS[name]}还没有数据，或者连不上")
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


def _show_unit(c: Catalog, u: Unit) -> None:
    s = u.stats
    stars = lambda values: " / ".join(f"{v:g}" for v in values)  # noqa: E731
    print(f"{u.name}（{u.cost} 费，{u.role}）  {_names(c, u.traits)}")
    print(f"  生命 {stars(s.health)}  攻击 {stars(s.attack)}  攻速 {s.attack_speed:g}  射程 {s.attack_range}"
          f"  护甲 {s.armor:g}  魔抗 {s.magic_resist:g}  法力 {s.mana_start:g} / {s.mana_max:g}")
    print(f"  {u.skill}：" + u.skill_text.replace("\n", "\n    "))
    used = [l.name for l in c.lineups if any(p.unit == u.id for p in l.final)]
    if used:
        print(f"  出现在 {len(used)} 套官方推荐阵容里：" + "；".join(used[:5]))


def cmd_show(args, settings: Settings) -> int:
    """按名字查弈子、羁绊、装备或强化符文。"""
    c = _catalog(args, settings)
    units = c.units_named(args.name)
    traits = [t for t in c.traits.values() if t.name == args.name]
    items = [i for i in c.items.values() if i.name == args.name]
    augments = [a for a in c.augments.values() if a.name == args.name]
    for u in units:
        _show_unit(c, u)
    for t in traits:
        print(f"{t.name}（{'单人羁绊' if t.unique else '羁绊'}）\n  " + t.text.replace("\n", "\n  "))
        for lv in t.levels:
            print(f"  {lv.count} 人：{lv.text}")
        members = sorted((u for u in c.units.values() if t.id in u.traits), key=lambda u: u.cost)
        print("  弈子：" + "、".join(f"{u.name}({u.cost})" for u in members))
    for i in items:
        recipe = " + ".join(p.name for r in i.recipe if (p := c.item(r)))
        print(f"{i.name}（{i.kind_label}）" + (f"  {recipe}" if recipe else "") + "\n  " + i.text.replace("\n", "\n  "))
    for a in augments:
        print(f"{a.name}（{a.tier_label}强化符文）\n  " + a.text.replace("\n", "\n  "))
    if not (units or traits or items or augments):
        raise SystemExit(f"云顶资料里没有「{args.name}」")
    return 0


def _show_lineup(c: Catalog, l: Lineup) -> None:
    print(f"[{l.grade}] {l.name}  {l.level} 级  作者：{l.author}")
    print("   " + " ".join(("★" if p.carry else "") + c.units[p.unit].name for p in l.final))
    for p in l.final:
        if p.items:
            print(f"     {c.units[p.unit].name}：" + "、".join(c.items[i].name for i in p.items))
    if l.augments:
        print("   强化符文：" + "、".join(c.augments[a].name for a in l.augments))


def cmd_lineups(args, settings: Settings) -> int:
    c = _catalog(args, settings)
    unit = None
    if args.unit:
        found = {u.id for u in c.units_named(args.unit)}
        if not found:
            raise SystemExit(f"找不到弈子「{args.unit}」")
        unit = found
    shown = [l for l in c.lineups if unit is None or any(p.unit in unit for p in l.final)]
    for l in shown[: args.top]:
        _show_lineup(c, l)
    print(f"共 {len(shown)} 套。评级是官方作者人工评的，不是胜率。{ATTRIBUTION}")
    return 0


def cmd_comps(args, settings: Settings) -> int:
    c = _catalog(args, settings)
    stats = _stats(args, settings, c)
    for r in rate_comps(stats, c)[: args.top]:
        p = r.comp.place
        like = f"  ≈ 官方{r.lineup.name}" if r.lineup else ""
        print(f"[{r.tier}] {r.avg:.2f}±{r.margin:.2f}  前四 {p.top4:.0%}  {p.n:>6,} 局  {r.name}{'（赌三星）' if r.comp.reroll else ''}{like}")
    print(stats.describe())
    return 0


def cmd_items(args, settings: Settings) -> int:
    c = _catalog(args, settings)
    stats = _stats(args, settings, c)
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


def add_parser(sub) -> None:
    p: argparse.ArgumentParser = sub.add_parser("tft", help="云顶之弈资料")
    p.add_argument("--dir", help="资料缓存目录（默认在程序数据目录的 tft 下）")
    p.add_argument("--source", choices=list(SOURCE_LABELS), help="用哪个来源的统计数据（默认读设置）")
    tft = p.add_subparsers(dest="tft_cmd", required=True)
    tft.add_parser("update", help="下载 / 更新云顶资料").set_defaults(func=cmd_update)
    s = tft.add_parser("units", help="弈子列表")
    s.add_argument("--cost", type=int)
    s.set_defaults(func=cmd_units)
    s = tft.add_parser("show", help="按名字查弈子、羁绊、装备或强化符文")
    s.add_argument("name")
    s.set_defaults(func=cmd_show)
    s = tft.add_parser("lineups", help="官方推荐阵容")
    s.add_argument("--unit", help="只看包含这个弈子的")
    s.add_argument("--top", type=int, default=10)
    s.set_defaults(func=cmd_lineups)
    s = tft.add_parser("comps", help="阵容排行（外服高分段的平均名次）")
    s.add_argument("--top", type=int, default=20)
    s.set_defaults(func=cmd_comps)
    s = tft.add_parser("items", help="某个弈子的装备排行")
    s.add_argument("name")
    s.add_argument("--top", type=int, default=8)
    s.set_defaults(func=cmd_items)
