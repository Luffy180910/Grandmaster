"""云顶模拟器自动巡检与真机校准工具：对照 CommunityDragon 核查数值漂移、回归评估真机对局并拟合温度参数。

用法：
  python tools/calibrate_tft_sim.py --tft-dir <tft目录> [--cdragon <cdragon.json>] [--fetch]
                                    [--fixture tests/engine/tft/real_battles_s19.json]
                                    [--pvp-cache <108场缓存.pkl>]
"""

from __future__ import annotations

import argparse
import json
import pickle
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from grandmaster.data.tft.cdragon import fetch_cdragon_set, load_cdragon, with_cdragon
from grandmaster.data.tft.source import load_catalog
from grandmaster.engine.tft.battle_sim import (
    SimBoard,
    SimUnit,
    catalog_ruleset_json,
    catalog_to_ruleset,
    predict_battle,
)
from grandmaster.engine.tft.sim_calibration import (
    evaluate_predictions,
    fit_temperature,
    leave_one_game_out_cv,
)


def _find_default_tft_dir() -> Path | None:
    cache = Path.home() / "Library" / "Caches" / "grandmaster-pack" / "releases"
    if cache.is_dir():
        for d in sorted(cache.iterdir(), reverse=True):
            hit = next(d.rglob("current.txt"), None)
            if hit is not None and hit.parent.name == "tft":
                return hit.parent
    return None


def audit_cdragon_delta(base_cat, cd_cat) -> None:
    rs_old = catalog_to_ruleset(base_cat)
    rs_new = catalog_to_ruleset(cd_cat)
    print(f"\n=== 1. CommunityDragon S{cd_cat.set_no} 规则覆盖与数值同步审计 ===")
    print(
        f"  弈子：{len(rs_old['units'])} → {len(rs_new['units'])} | "
        f"羁绊：{len(rs_old['traits'])} → {len(rs_new['traits'])} | "
        f"装备：{len(rs_old['items'])} → {len(rs_new['items'])} | "
        f"海克斯：{len(rs_old['augments'])} → {len(rs_new['augments'])}"
    )

    # 弈子面板变更
    old_u = {u["id"]: u for u in rs_old["units"]}
    u_changes = []
    for u in rs_new["units"]:
        ou = old_u.get(u["id"])
        if not ou:
            continue
        diffs = []
        for k in ("health", "attack", "armor", "magic_resist", "attack_speed", "attack_range", "mana_max", "mana_start"):
            if ou[k] != u[k]:
                diffs.append(f"{k}:{ou[k]}->{u[k]}")
        if ou.get("skill_v2") != u.get("skill_v2"):
            diffs.append("skill_v2")
        if diffs:
            u_changes.append((u["name"], diffs))
    print(f"  弈子校准条目：{len(u_changes)} 处")
    for name, diffs in u_changes[:12]:
        print(f"    - {name}: {', '.join(diffs)}")

    # 装备面板变更
    old_i = {i["id"]: i for i in rs_old["items"]}
    i_changes = []
    for it in rs_new["items"]:
        oi = old_i.get(it["id"])
        if not oi:
            continue
        diffs = [f"{k}:{oi['stats'][k]}->{it['stats'][k]}" for k in it["stats"] if oi["stats"].get(k) != it["stats"][k]]
        if diffs:
            i_changes.append((it["name"], diffs))
    print(f"  装备校准条目：{len(i_changes)} 处")
    for name, diffs in i_changes[:15]:
        print(f"    - {name}: {', '.join(diffs)}")

    # 羁绊档位变更
    old_t = {t["id"]: t for t in rs_old["traits"]}
    t_changes = []
    for tr in rs_new["traits"]:
        ot = old_t.get(tr["id"])
        if ot and ot["breakpoints"] != tr["breakpoints"]:
            t_changes.append(tr["name"])
    print(f"  羁绊校准条目：{len(t_changes)} 处 {t_changes[:15]}")


def eval_fixture(base_cat, cd_cat, fixture_path: Path, runs: int = 400) -> None:
    if not fixture_path.is_file():
        return
    raw_doc = json.loads(fixture_path.read_text(encoding="utf-8"))
    rows = raw_doc.get("rounds", raw_doc) if isinstance(raw_doc, dict) else raw_doc
    print(f"\n=== 2. 脱敏真机基准回归（{fixture_path.name}, n={len(rows)}） ===")
    for label, cat in (("无 CDragon（旧静态表）", base_cat), ("启用 CDragon 校准", cd_cat)):
        rules = catalog_ruleset_json(cat)
        samples: list[tuple[float, int]] = []
        unit_err: dict[str, list[float]] = defaultdict(list)
        for r in rows:
            ta = SimBoard(tuple(SimUnit(u["unit_id"], u["star"], u["row"], u["col"], tuple(u.get("items", ()))) for u in r["team_a"]))
            tb = SimBoard(tuple(SimUnit(u["unit_id"], u["star"], u["row"], u["col"], tuple(u.get("items", ()))) for u in r["team_b"]))
            res = predict_battle(cat, ta, tb, stage=r.get("stage", "4-2"), runs=runs, seed=42, ruleset_json=rules)
            y = 1 if r.get("actual_win", r.get("actual")) else 0
            samples.append((res.win_rate, y))
            err = res.win_rate - y  # >0 表示模拟器高估己方
            for u in ta.units:
                unit_err[u.unit_id].append(err)
            for u in tb.units:
                unit_err[u.unit_id].append(-err)
        fit = fit_temperature(samples)
        print(
            f"  {label:22s}: Raw WinAcc={fit.raw.win_acc:.1%} Brier={fit.raw.brier:.3f} ECE={fit.raw.ece:.3f} | "
            f"Cal(T={fit.temperature:.2f}) Brier={fit.calibrated.brier:.3f} ECE={fit.calibrated.ece:.3f}"
        )
        if label.startswith("启用"):
            ranked = sorted(
                ((sum(es) / len(es), len(es), uid) for uid, es in unit_err.items() if len(es) >= 3),
                key=lambda x: -abs(x[0]),
            )
            print("  高残差弈子 Top-8（正值=模拟高估，负值=模拟低估）：")
            for mean_e, cnt, uid in ranked[:8]:
                uname = cat.unit(uid).name if cat.unit(uid) else uid
                print(f"    - {uname:8s} (n={cnt:2d}): mean_err={mean_e:+.3f}")


def eval_pvp_cache(base_cat, cd_cat, cache_path: Path, gallery_path: Path, trait_icons_dir: Path | None, runs: int = 400) -> None:
    if not cache_path.is_file() or not gallery_path.is_file():
        return
    from PIL import Image

    from grandmaster.data.icon_urls import icon_file_name
    from grandmaster.data.tft.stats_source import StatsSource
    from grandmaster.engine.tft.board_infer import RawSlot, infer_match
    from grandmaster.vision.tft.gallery import UnitGallery
    from grandmaster.vision.tft.traits import TraitTemplates, read_traits_zero_ocr

    cached = pickle.loads(cache_path.read_bytes())
    gal = UnitGallery.load(base_path=gallery_path)
    stats = StatsSource(cache_path.parent).load(cd_cat).get("master") if (cache_path.parent / "meta.json").is_file() else None
    ttpl = None
    battles_root = cache_path.parent / "battles_20261231"
    if trait_icons_dir and trait_icons_dir.is_dir():
        ttpl = TraitTemplates({t.id: trait_icons_dir / icon_file_name(t.icon) for t in cd_cat.traits.values() if t.icon})

    traits_list = []
    for gname, st, *_ in cached:
        tr = ()
        if ttpl is not None and (p := battles_root / gname / f"{st}_open.png").is_file():
            with Image.open(p) as im:
                rgb = im.convert("RGB")
                tr = read_traits_zero_ocr(rgb, ttpl, native=rgb)
        traits_list.append(tr)

    print(f"\n=== 3. 全量 7 局真机 PvP 留一局交叉验证（n={len(cached)}） ===")
    for label, cat in (("无 CDragon（旧静态表）", base_cat), ("启用 CDragon 校准", cd_cat)):
        rules = catalog_ruleset_json(cat)
        by_game: dict[str, list[tuple[float, int]]] = defaultdict(list)
        by_game_clean4: dict[str, list[tuple[float, int]]] = defaultdict(list)
        unit_err: dict[str, list[float]] = defaultdict(list)
        for (gname, st, snum, actual, _chp, sa, sb, fa, fb), tr in zip(cached, traits_list):
            ms = gal.match_pairs(fa, fb, top_k=5)
            na = len(sa)
            raw_a = [RawSlot(r, c, st_, it, ms[i].candidates, ms[i].confident) for i, (r, c, st_, it) in enumerate(sa)]
            raw_b = [RawSlot(r, c, st_, it, ms[na + i].candidates, ms[na + i].confident) for i, (r, c, st_, it) in enumerate(sb)]
            inf = infer_match(cat, stats, stage=st, slots_a=raw_a, slots_b=raw_b, raw_traits=tr)
            res = predict_battle(cat, inf.team_a, inf.team_b, stage=st, runs=runs, seed=42, ruleset_json=rules)
            by_game[gname].append((res.win_rate, actual))
            if snum >= 4 and len(sa) >= 3 and len(sb) >= 3 and abs(len(sa) - len(sb)) <= 2:
                by_game_clean4[gname].append((res.win_rate, actual))
            err = res.win_rate - actual
            for u, m in zip(inf.team_a.units, inf.meta_a):
                if m.confident:
                    unit_err[u.unit_id].append(err)
            for u, m in zip(inf.team_b.units, inf.meta_b):
                if m.confident:
                    unit_err[u.unit_id].append(-err)

        avg_t, raw_m, logo_m = leave_one_game_out_cv(list(by_game.items()))
        avg_t4, raw_4, logo_4 = leave_one_game_out_cv(list(by_game_clean4.items()))
        print(
            f"  {label:22s} 全量({raw_m.n}): Raw WinAcc={raw_m.win_acc:.1%} Brier={raw_m.brier:.3f} ECE={raw_m.ece:.3f} "
            f"→ LOGO-CV(T≈{avg_t:.2f}) Brier={logo_m.brier:.3f} ECE={logo_m.ece:.3f}"
        )
        print(
            f"  {label:22s} 4+干净({raw_4.n}): Raw WinAcc={raw_4.win_acc:.1%} Brier={raw_4.brier:.3f} ECE={raw_4.ece:.3f} "
            f"→ LOGO-CV(T≈{avg_t4:.2f}) Brier={logo_4.brier:.3f} ECE={logo_4.ece:.3f}"
        )
        if label.startswith("启用"):
            ranked = sorted(
                ((sum(es) / len(es), len(es), uid) for uid, es in unit_err.items() if len(es) >= 6),
                key=lambda x: -abs(x[0]),
            )
            print("  高置信真机残差 Top-10 弈子（正值=模拟高估，负值=模拟低估）：")
            for mean_e, cnt, uid in ranked[:10]:
                uname = cat.unit(uid).name if cat.unit(uid) else uid
                print(f"    - {uname:8s} (n={cnt:2d}): mean_err={mean_e:+.3f}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="云顶模拟器 CommunityDragon 自动巡检与真机校准")
    ap.add_argument("--tft-dir", type=Path, default=None, help="云顶资料目录（含 current.txt）")
    ap.add_argument("--cdragon", type=Path, default=None, help="本地 cdragon.json 或 s19_full.json 路径")
    ap.add_argument("--fetch", action="store_true", help="在线拉取最新 CommunityDragon 并刷新 data/cdragon/s<N>/cdragon.json")
    ap.add_argument("--fixture", type=Path, default=Path("tests/engine/tft/real_battles_s19.json"))
    ap.add_argument("--pvp-cache", type=Path, default=None)
    ap.add_argument("--trait-icons", type=Path, default=None)
    ap.add_argument("--runs", type=int, default=400)
    args = ap.parse_args(argv)

    tft_dir = args.tft_dir or _find_default_tft_dir()
    if tft_dir is None:
        raise SystemExit("未找到云顶资料目录，请通过 --tft-dir 指定")
    base_cat = load_catalog(tft_dir)
    if base_cat is None:
        raise SystemExit(f"无法读取云顶资料：{tft_dir}")
    # 剥离可能已随目录加载的 cdragon，用于干净前后对比
    raw_base = with_cdragon(base_cat, None) if getattr(base_cat, "cdragon", None) is None else base_cat.__class__(
        season=base_cat.season, patch=base_cat.patch, updated=base_cat.updated,
        units=base_cat.units, traits=base_cat.traits, items=base_cat.items, augments=base_cat.augments, warnings=base_cat.warnings,
    )

    cd_path = args.cdragon
    if args.fetch and raw_base.set_no:
        trimmed = fetch_cdragon_set(raw_base.set_no)
        if trimmed is None:
            raise SystemExit("从 CommunityDragon 拉取失败")
        out_p = Path("data/cdragon") / f"s{raw_base.set_no}" / "cdragon.json"
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(trimmed, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        cd_path = out_p
        print(f"已刷新精简 CDragon 数据 → {out_p}（{out_p.stat().st_size / 1024:.0f} KB）")

    if cd_path is None and raw_base.set_no:
        for cand in (
            Path("data/cdragon") / f"s{raw_base.set_no}" / "cdragon.json",
            Path("data/cdragon") / f"s{raw_base.set_no}" / f"s{raw_base.set_no}_full.json",
        ):
            if cand.is_file():
                cd_path = cand
                break

    cd_data = load_cdragon(cd_path, raw_base.set_no) if cd_path else None
    if cd_data is None:
        raise SystemExit(f"未找到可用 CDragon 数据（{cd_path}），可加 --fetch 拉取")
    cd_cat = with_cdragon(raw_base, cd_data)

    audit_cdragon_delta(raw_base, cd_cat)
    eval_fixture(raw_base, cd_cat, args.fixture, runs=args.runs)
    if args.pvp_cache:
        gal_p = Path(__file__).resolve().parents[1] / "src" / "grandmaster" / "data" / "tft" / f"gallery_s{raw_base.set_no}.npz"
        eval_pvp_cache(raw_base, cd_cat, args.pvp_cache, gal_p, args.trait_icons, runs=args.runs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
