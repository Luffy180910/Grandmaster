"""云顶的命令行：``grandmaster tft update``、``units``、``show 阿狸``、``comps``、``items``、``items 阿狸``。"""

from __future__ import annotations

import argparse
from pathlib import Path

from grandmaster.app.cli_tft_client import cmd_client, cmd_screen
from grandmaster.config import Settings
from grandmaster.data.bundled import bundled_icons_dir, bundled_tft_dir
from grandmaster.data.icon_urls import icon_file_name
from grandmaster.data.tft import AUGMENT_TIERS, ITEM_KINDS, Catalog, Item, TftDataError, TftSource, Trait, Unit
from grandmaster.data.tft.local import load_local
from grandmaster.data.tft.source import ATTRIBUTION
from grandmaster.data.tft.stats import RANKS, StatsFormatError, TftStats
from grandmaster.data.tft.stats_source import ByRank, StatsSource, StatsUnavailable
from grandmaster.engine.tft.battle_sim import SimUnavailable, board_from_units, predict_battle
from grandmaster.engine.tft.board_infer import RawPanelUnit, RawSlot, infer_match
from grandmaster.engine.tft.comps import rank_items, rate_builds, rate_comps, rate_items
from grandmaster.vision.tft.board import IconTemplates, scan_board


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


def cmd_board(args, settings: Settings) -> int:
    """离线识别一张云顶棋盘截图；双边都有弈子时自动跑蒙特卡洛预测胜率。"""
    from PIL import Image

    c = _catalog(args, settings)
    by_rank = _local(args, settings)[1]
    stats = by_rank.get("master") or next(iter(by_rank.values()), None)
    icon_dirs = [d for d in (Path(args.icons) if args.icons else None, bundled_icons_dir(), settings.resolved_data_dir() / "icons") if d]

    def resolve_icons(urls: dict[str, str]) -> dict[str, Path]:
        out: dict[str, Path] = {}
        for k, url in urls.items():
            if not url:
                continue
            fn = icon_file_name(url)
            for d in icon_dirs:
                p = d / fn
                if p.is_file():
                    out[k] = p
                    break
        return out

    tpl = IconTemplates(
        resolve_icons({it.id: it.icon for it in c.items.values()}),
        resolve_icons({u.id: u.icon for u in c.units.values()}),
    )
    with Image.open(args.image) as im:
        raw = scan_board(im.convert("RGB"), tpl)
    inferred = infer_match(
        c, stats, stage=raw.stage,
        slots_a=[RawSlot(s.row, s.col, s.star, s.items) for s in raw.team_a],
        slots_b=[RawSlot(s.row, s.col, s.star, s.items) for s in raw.team_b],
        panel_units=[RawPanelUnit(p.unit_id, p.star) for p in raw.panel_units],
        raw_traits=raw.traits,
    )
    print(f"阶段 {raw.stage or '未知'} · 己方 {len(inferred.team_a.units)} 人 · 敌方 {len(inferred.team_b.units)} 人 · 伤害面板 {len(raw.panel_units)} 人")
    for label_side, board in (("己方", inferred.team_a), ("敌方", inferred.team_b)):
        for u in board.units:
            uname = c.unit(u.unit_id).name if c.unit(u.unit_id) else u.unit_id
            gear = " / ".join(c.item(i).name for i in u.items if c.item(i)) or "无装备"
            print(f"  [{label_side}] ({u.row},{u.col}) {uname} {u.star}星  {gear}")
    if inferred.team_a.units and inferred.team_b.units:
        try:
            res = predict_battle(c, inferred.team_a, inferred.team_b, stage=inferred.stage, runs=args.runs)
            print(f"自动预测：己方胜率 {res.win_rate:.1%}  敌方 {res.loss_rate:.1%}（{res.runs:,} 局，{res.elapsed_ms:.1f} ms）")
        except SimUnavailable as exc:
            print(str(exc))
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
    s = tft.add_parser("board", help="离线识别一张云顶棋盘截图并自动预测胜率")
    s.add_argument("image")
    s.add_argument("--icons", help="图标目录（默认用内置或缓存的图标目录）")
    s.add_argument("--runs", type=int, default=1000)
    s.set_defaults(func=cmd_board)
