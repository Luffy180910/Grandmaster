"""命令行工具：更新数据、查看排行、模拟三选一、调试 OCR 和客户端连接。

示例::

    grandmaster update
    grandmaster champs --top 20
    grandmaster augments 亚索 --rarity gold
    grandmaster pick 亚索 鼓声暴起低音轰鸣 暴击律动 神圣干预
    grandmaster build 亚索 --owned 命运之武器
    grandmaster ocr-test 截图.png
    grandmaster lcu
    grandmaster tft update
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from grandmaster.app import cli_tft
from grandmaster.config import BANDS, Settings
from grandmaster.data.aram import ATTRIBUTION, Dataset, DataSource, DataSourceError
from grandmaster.engine.aram import AugmentModel, BandComparison, ChampionAdvisor, advise_selection, build_advice
from grandmaster.vision.matcher import AugmentMatcher


def _print(*args) -> None:
    print(*args, flush=True)


def _dataset_dir(args, settings: Settings) -> Path:
    if args.data:
        root = Path(args.data)
        latest = root / "latest.json"
        if latest.exists():  # aramhex-data 仓库根目录
            return root / json.loads(latest.read_text(encoding="utf-8-sig"))["path"]
        return root
    source = DataSource(settings.resolved_data_dir(), mirrors=settings.manifest_mirrors or None)
    local = source.current()
    if local is None:
        _print("本地没有数据，正在下载…")
        local = source.sync(progress=lambda name, i, n: _print(f"  [{i}/{n}] {name}"))
    return local.directory


def _load(args, settings: Settings) -> Dataset:
    return Dataset.load(_dataset_dir(args, settings), band=args.band or settings.band)


def _champion(ds: Dataset, name: str):
    champ = ds.champion_by_name(name)
    if champ is None:
        candidates = [c for c in ds.champions.values() if name in c.name or name in c.title]
        if len(candidates) == 1:
            champ = candidates[0]
        else:
            hint = "、".join(c.name for c in candidates[:10]) or "无"
            raise SystemExit(f"找不到英雄「{name}」（候选：{hint}）")
    return champ


def _augment_ids(ds: Dataset, names: list[str]) -> list[int]:
    matcher = AugmentMatcher(ds.augment_names())
    ids = []
    for n in names:
        m = matcher.match_text(n)
        if not m:
            raise SystemExit(f"找不到海克斯「{n}」")
        ids.append(m[0])
    return ids


# ---------------------------------------------------------------------- 命令
def cmd_update(args, settings: Settings) -> int:
    source = DataSource(settings.resolved_data_dir(), mirrors=settings.manifest_mirrors or None)
    try:
        local = source.sync(progress=lambda name, i, n: _print(f"  [{i}/{n}] {name}"))
    except DataSourceError as exc:
        _print(f"更新失败：{exc}")
        return 1
    _print(f"数据已就绪：{local.patch} {local.mode} seq={local.seq} → {local.directory}")
    _print(f"来源：{ATTRIBUTION}")
    return 0


def cmd_import(args, settings: Settings) -> int:
    source = DataSource(settings.resolved_data_dir())
    local = source.import_local(args.repo)
    _print(f"已导入：{local.patch} {local.mode} seq={local.seq} → {local.directory}")
    return 0


def cmd_champs(args, settings: Settings) -> int:
    ds = _load(args, settings)
    adv = ChampionAdvisor(ds)
    _print(ds.describe())
    for i, (cid, wr) in enumerate(adv.tier_list()[: args.top], 1):
        c = ds.champions[cid]
        _print(f"{i:>3}. {c.name:<6} 胜率(平滑) {wr:.2%}  原始 {c.win_rate:.2%}  {c.games:>9,} 局")
    return 0


def cmd_augments(args, settings: Settings) -> int:
    ds = _load(args, settings)
    model = AugmentModel(ds, strength=settings.augment_prior_strength)
    champ = _champion(ds, args.champion)
    _print(f"{ds.describe()} · {champ.name} 基线胜率 {model.baseline(champ.id):.2%}")
    bands = BandComparison.load(ds.directory, excluded=ds.meta.excluded_augments) if ds.directory else None
    for s in model.ranking(champ.id, args.rarity)[: args.top]:
        gap = bands.get(champ.id, s.augment.id) if bands else None
        band = f"  [{gap.short}]" if gap else ""
        _print(
            f"{s.rank:>3}. [{s.tier}] {s.augment.name:<10} {s.augment.rarity_label} Δ{s.delta_pp:+5.1f}%  "
            f"胜率 {s.win_rate:.1%}  {s.games:>8,} 局{band}  {'；'.join(s.reasons)}"
        )
    if bands is not None:
        gaps = bands.for_champion(champ.id)
        if gaps:
            _print(f"\n前 5% 和娱乐局差别明显的海克斯（{len(gaps)} 张，只列超出随机波动的）：")
            for g in gaps[: args.top]:
                _print(f"  {ds.augments[g.augment_id].name if g.augment_id in ds.augments else g.augment_id:<10} {g.text}；{g.detail}")
    return 0


def cmd_pick(args, settings: Settings) -> int:
    ds = _load(args, settings)
    model = AugmentModel(ds, strength=settings.augment_prior_strength)
    champ = _champion(ds, args.champion)
    ids = _augment_ids(ds, args.augments)
    owned = _augment_ids(ds, args.owned) if args.owned else []
    advice = advise_selection(model, champ.id, ids, owned, round_no=args.round)
    if advice is None:
        _print("没有可评估的海克斯")
        return 1
    _print(f"{champ.name}（基线 {model.baseline(champ.id):.2%}）· {advice.rarity} 卡池 {advice.pool_size} 张，平均 Δ{advice.pool_mean_pp:+.1f}%")
    for card in advice.cards:
        s = card.score
        mark = "★" if card.is_best else " "
        edge = f"（{s.augment.rarity_label}多算 {card.edge_pp:+.1f}%）" if advice.mixed and card.edge_pp else ""
        _print(f" {mark} [{s.tier}] {s.augment.name:<10} Δ{s.delta_pp:+5.1f}%{edge}  胜率 {s.win_rate:.1%}  → {card.label}")
    _print(advice.summary)
    return 0


def cmd_build(args, settings: Settings) -> int:
    ds = _load(args, settings)
    model = AugmentModel(ds)
    champ = _champion(ds, args.champion)
    owned = _augment_ids(ds, args.owned) if args.owned else []
    enemies = [_champion(ds, n).id for n in args.enemies] if getattr(args, "enemies", None) else []
    advice = build_advice(ds, champ.id, owned, (), model, enemy_ids=enemies)
    if advice.full_build:
        _print(f"{champ.name} 推荐六件：" + " → ".join(i.name for i in advice.full_build))
    if advice.enemy is not None:
        _print("  " + advice.enemy.label)
    _print(f"{champ.name} 三件套：")
    for i, r in enumerate(advice.routes, 1):
        names = " → ".join(it.name for it in r.items)
        wr = f"{r.win_rate:.1%}" if r.win_rate is not None else "-"
        _print(f"  {i}. {names}   胜率 {wr}  {r.games:,} 局  占比 {r.pick:.1%}")
    if advice.next_items:
        _print("第四到六件可选（相对本英雄其他成装）：")
        for o in advice.next_items:
            extra = f"  ← {o.reason}" if o.reason else ""
            _print(f"  {o.name:<10} {o.share:>4.0%} 做过  Δ{o.delta_pp:+.1f}%{extra}")
    if advice.boots:
        _print("鞋：" + "；".join(f"{o.name} {o.share:.0%}" + (f"（{o.reason}）" if o.reason else "") for o in advice.boots))
    for d in advice.destiny:
        _print(f"  命运之武器：{d.name}  胜率 {d.win_rate:.1%}  相对本英雄 {d.delta_pp:+.1f}%")
    for h in advice.hints:
        _print("  " + h)
    return 0


def cmd_ocr_test(args, settings: Settings) -> int:
    """把一张游戏截图当作屏幕，走一遍和程序里一样的识别流程。"""
    from PIL import Image

    from grandmaster.geometry import Rect
    from grandmaster.vision.aram.scanner import CardScanner
    from grandmaster.vision.ocr import create_backend

    ds = _load(args, settings)
    backend = create_backend(args.backend, settings.ocr_language)
    image = Image.open(args.image).convert("RGB")
    if args.debug_shot:  # scan-debug 里的截图只有中间一块，补回整个窗口的大小
        left, top, right, bottom = settings.scan_region
        full = Image.new("RGB", (round(image.width / (right - left)), round(image.height / (bottom - top))))
        full.paste(image, (round(full.width * left), round(full.height * top)))
        image = full
    window = Rect(0, 0, image.width, image.height)
    scanner = CardScanner(backend, AugmentMatcher(ds.augment_names()), settings.scan_region,
                          window_finder=lambda: window, grabber=lambda r: image.crop((r.left, r.top, r.right, r.bottom)))
    result = scanner.scan(deep=True)
    _print(f"OCR 后端：{backend.name}，{result.elapsed_ms:.0f} ms")
    if not result.slots:
        _print("没有看到选海克斯的界面")
        return 2
    for i, slot in enumerate(result.slots, 1):
        if slot.card is not None:
            _print(f"  第 {i} 张：{slot.card.name}（id={slot.card.augment_id}，相似度 {slot.card.score:.0f}）")
        else:
            _print(f"  第 {i} 张：" + (f"没认出来，读到 {slot.texts}" if slot.visible else "看不到"))
    return 0 if any(s.card for s in result.slots) else 2


def cmd_lcu(args, settings: Settings) -> int:
    from grandmaster.data.aram.my_games import read_history
    from grandmaster.game.lcu import LcuAccessDenied, LcuClient, find_credentials
    from grandmaster.game.live import LiveClient
    from grandmaster.game.mode import MODE_LABELS, detect_mode

    try:
        creds = find_credentials(settings.extra_lockfile_dirs)
    except LcuAccessDenied as exc:
        _print(str(exc))
        return 1
    queue = None
    if creds is None:
        _print("没有找到正在运行的英雄联盟客户端")
    else:
        lcu = LcuClient(creds, timeout=10.0)  # 客户端取战绩有时要等几秒
        _print(f"客户端端口 {creds.port}（{creds.source}）")
        queue = lcu.queue_id()
        _print(f"  阶段：{lcu.gameflow_phase()}  队列：{queue}")
        cs = lcu.champ_select()
        if cs:
            _print(f"  选人：{cs}")
        found = read_history(lcu, settings.queue_ids)
        if found is None:
            _print("  战绩：客户端没有给")
        else:
            games = found[0]
            _print(f"  战绩：读到自己的 {len(games)} 局海斗，其中 {sum(bool(g.augments) for g in games)} 局有海克斯")
    live = LiveClient().state()
    _print(f"游戏内：{live}" if live else "当前不在游戏中")
    mode = detect_mode(live.game_mode if live else None, queue, settings.queue_ids, settings.tft_queue_ids)
    _print(f"判断为：{MODE_LABELS.get(mode or '', '不知道（没有游戏模式和队列编号）')}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="grandmaster", description="Grandmaster 命令行")
    p.add_argument("--data", help="数据目录：aramhex-data 仓库根目录，或某个 patches/<版本>/<规则> 目录")
    p.add_argument("--band", choices=list(BANDS), help="统计分段（默认读设置）")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("update", help="下载 / 更新数据").set_defaults(func=cmd_update)
    s = sub.add_parser("import", help="从本地 aramhex-data 仓库导入数据")
    s.add_argument("repo")
    s.set_defaults(func=cmd_import)

    s = sub.add_parser("champs", help="英雄胜率排行")
    s.add_argument("--top", type=int, default=30)
    s.set_defaults(func=cmd_champs)

    s = sub.add_parser("augments", help="某英雄的海克斯排行")
    s.add_argument("champion")
    s.add_argument("--rarity", choices=["silver", "gold", "prismatic"])
    s.add_argument("--top", type=int, default=20)
    s.set_defaults(func=cmd_augments)

    s = sub.add_parser("pick", help="比较几张海克斯")
    s.add_argument("champion")
    s.add_argument("augments", nargs="+")
    s.add_argument("--round", type=int, choices=(1, 2, 3, 4), help="第几次选海克斯，影响重随的卡池")
    s.add_argument("--owned", nargs="*", default=[])
    s.set_defaults(func=cmd_pick)

    s = sub.add_parser("build", help="出装建议")
    s.add_argument("champion")
    s.add_argument("--owned", nargs="*", default=[])
    s.add_argument("--enemies", nargs="*", default=[], help="对面英雄名（估算对面伤害类型，调整防装）")
    s.set_defaults(func=cmd_build)

    s = sub.add_parser("ocr-test", help="用一张游戏截图试试识别")
    s.add_argument("image")
    s.add_argument("--backend", default="auto", choices=["auto", "windows", "rapidocr"])
    s.add_argument("--debug-shot", action="store_true", help="图片是程序存在 scan-debug 里的截图")
    s.set_defaults(func=cmd_ocr_test)

    sub.add_parser("lcu", help="检查客户端连接").set_defaults(func=cmd_lcu)
    cli_tft.add_parser(sub)
    return p


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    args = build_parser().parse_args(argv)
    return args.func(args, Settings.load())


if __name__ == "__main__":
    raise SystemExit(main())
