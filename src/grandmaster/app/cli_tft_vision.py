"""云顶棋盘离线读屏与 3D 视觉 Few-shot 样本库命令行：``tft board``、``tft vision status``、``tft vision learn``。"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from grandmaster.config import Settings
from grandmaster.data.bundled import bundled_icons_dir, bundled_tft_gallery, bundled_tft_vision_model
from grandmaster.data.icon_urls import icon_file_name
from grandmaster.data.tft.battle_capture import ENEMY_TOP_MAX_Y
from grandmaster.data.tft.model import Catalog
from grandmaster.data.tft.stats import TftStats
from grandmaster.engine.tft.battle_sim import SimUnavailable, predict_battle
from grandmaster.engine.tft.board_infer import RawPanelUnit, RawSlot, infer_match
from grandmaster.vision.tft.board import BoardScan, IconTemplates, scan_board
from grandmaster.vision.tft.embedder import MODEL_FILE, BoardEmbedder, resolve_model_path
from grandmaster.vision.tft.gallery import UnitGallery, VisualMatch

VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".avi", ".webm"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp"}


def resolve_templates(catalog: Catalog, settings: Settings, icons_arg: str | None = None) -> IconTemplates:
    icon_dirs = [d for d in (Path(icons_arg) if icons_arg else None, bundled_icons_dir(), settings.resolved_data_dir() / "icons") if d]

    def pick(urls: dict[str, str]) -> dict[str, Path]:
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

    return IconTemplates(
        pick({it.id: it.icon for it in catalog.items.values()}),
        pick({u.id: u.icon for u in catalog.units.values()}),
        pick({t.id: t.icon for t in catalog.traits.values()}),
    )


def load_vision(catalog: Catalog, settings: Settings) -> tuple[BoardEmbedder, UnitGallery, Path]:
    model = resolve_model_path([
        bundled_tft_vision_model(),
        settings.resolved_data_dir() / "tft" / "models" / MODEL_FILE,
    ])
    gal_path = settings.resolved_data_dir() / "tft" / "vision" / f"gallery_s{catalog.set_no or 0}.npz"
    gallery = UnitGallery.load(gal_path, bundled_tft_gallery(catalog.set_no))
    return BoardEmbedder(model), gallery, gal_path


def prioritize_scanned_frames(scans: list[tuple[Path, BoardScan]]) -> list[tuple[int, Path, BoardScan]]:
    """把帧按干净度排优先级：0=开打前约 0.5s 备战帧/侦查对手帧，1=普通备战帧，2=刚开打帧，3=战斗中杂帧。"""
    phases: list[str] = []
    for _path, raw in scans:
        enemy_top = sum(1 for s in raw.team_b if s.bar_y < ENEMY_TOP_MAX_Y)
        if raw.team_a and enemy_top == 0:
            phases.append("prep")
        elif (not raw.team_a) and raw.team_b and enemy_top == 0:
            phases.append("scout")
        elif raw.team_a and enemy_top >= 1:
            phases.append("combat")
        else:
            phases.append("other")

    ranked: list[tuple[int, int, Path, BoardScan]] = []
    n = len(scans)
    for idx, (path, raw) in enumerate(scans):
        ph = phases[idx]
        stem = path.stem.lower()
        if stem.endswith("_prep") or "_scout_" in stem or ph == "scout" or (ph == "prep" and idx + 1 < n and phases[idx + 1] == "combat"):
            pri = 0  # 开打前约 0.5 秒的备战定型帧与备战期侦查对手干净帧（无横幅、无特效）
        elif ph == "prep":
            pri = 1  # 其余备战帧
        elif stem.endswith("_open") or (ph == "combat" and (idx == 0 or phases[idx - 1] == "prep")):
            pri = 2  # 刚开打首帧
        else:
            pri = 3  # 战斗中混战帧
        ranked.append((pri, idx, path, raw))
    ranked.sort(key=lambda item: (item[0], item[1]))
    return [(pri, path, raw) for pri, _idx, path, raw in ranked]


def cmd_board(args, settings: Settings, catalog: Catalog, stats: TftStats | None) -> int:
    """离线识别一张云顶棋盘截图（结合零 OCR 羁绊图标与 3D 视觉样本库），双边都有弈子时自动跑蒙特卡洛预测胜率。"""
    from PIL import Image, ImageOps

    tpl = resolve_templates(catalog, settings, getattr(args, "icons", None))
    embedder, gallery, _ = load_vision(catalog, settings)
    with Image.open(args.image) as im:
        raw = scan_board(im.convert("RGB"), tpl)

    all_slots = [*raw.team_a, *raw.team_b]
    if embedder.available():
        bodies = [s.body for s in all_slots]
        feats = embedder.embed(bodies)
        feats_flip = embedder.embed([ImageOps.mirror(b) if b is not None else None for b in bodies])
    else:
        feats = feats_flip = [None] * len(all_slots)
    matches = gallery.match_pairs(feats, feats_flip, top_k=5) if len(gallery) else [VisualMatch() for _ in all_slots]
    na_raw = len(raw.team_a)
    matches_a, matches_b = matches[:na_raw], matches[na_raw:]

    inferred = infer_match(
        catalog,
        stats,
        stage=raw.stage,
        slots_a=[RawSlot(s.row, s.col, s.star, s.items, m.candidates, m.confident) for s, m in zip(raw.team_a, matches_a)],
        slots_b=[RawSlot(s.row, s.col, s.star, s.items, m.candidates, m.confident) for s, m in zip(raw.team_b, matches_b)],
        panel_units=[RawPanelUnit(p.unit_id, p.star) for p in raw.panel_units],
        raw_traits=raw.traits,
    )
    units_n, samples_n = gallery.stats()
    print(f"阶段 {raw.stage or '未知'} · 己方 {len(inferred.team_a.units)} 人 · 敌方 {len(inferred.team_b.units)} 人"
          f" · 羁绊 {len(inferred.traits_matched)} 项 · 伤害面板 {len(raw.panel_units)} 人 · 视觉库 {units_n} 种/{samples_n} 张")
    for label_side, board, metas in (("己方", inferred.team_a, inferred.meta_a), ("敌方", inferred.team_b, inferred.meta_b)):
        for u, meta in zip(board.units, metas):
            uname = catalog.unit(u.unit_id).name if catalog.unit(u.unit_id) else u.unit_id
            gear = " / ".join(catalog.item(i).name for i in u.items if catalog.item(i)) or "无装备"
            flag = "确认" if meta.confident else "待确认"
            extra = ""
            if not meta.confident and meta.candidates:
                top3 = "/".join(catalog.unit(c).name if catalog.unit(c) else c for c, _ in meta.candidates[:3])
                extra = f"  候选:{top3}"
            print(f"  [{label_side}] ({u.row},{u.col}) {uname} {u.star}星 [{flag}:{meta.source}]  {gear}{extra}")
    if inferred.team_a.units and inferred.team_b.units:
        try:
            res = predict_battle(catalog, inferred.team_a, inferred.team_b, stage=inferred.stage, runs=args.runs)
            print(f"自动预测：己方胜率 {res.win_rate:.1%}  敌方 {res.loss_rate:.1%}（{res.runs:,} 局，{res.elapsed_ms:.1f} ms）")
        except SimUnavailable as exc:
            print(str(exc))
    return 0


def cmd_vision_status(args, settings: Settings, catalog: Catalog) -> int:
    embedder, gallery, gal_path = load_vision(catalog, settings)
    units_n, samples_n = gallery.stats()
    print(f"模型：{'已就绪 ' + str(embedder.model_path) if embedder.available() else '未就绪（缺少模型或 onnxruntime）'}")
    print(f"样本库：{gal_path}（已记 {units_n} 个弈子，共 {samples_n} 张）")
    if units_n:
        counts = gallery.unit_counts()
        items = [f"{catalog.unit(uid).name if catalog.unit(uid) else uid}×{n}" for uid, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]
        print("  " + "、".join(items[:40]) + (" …" if len(items) > 40 else ""))
    return 0


def _iter_images(source: Path, fps: float) -> tuple[list[Path], Path | None]:
    if source.is_dir():
        return sorted(p for p in source.iterdir() if p.suffix.lower() in IMAGE_EXTS), None
    if source.is_file() and source.suffix.lower() in IMAGE_EXTS:
        return [source], None
    if source.is_file() and source.suffix.lower() in VIDEO_EXTS:
        if not shutil.which("ffmpeg"):
            raise SystemExit("找不到 ffmpeg，请先安装 ffmpeg 或先自行抽帧到文件夹再运行")
        tmp = Path(tempfile.mkdtemp(prefix="gm-tft-vision-"))
        cmd = ["ffmpeg", "-v", "error", "-i", str(source), "-vf", f"fps={fps}", str(tmp / "f_%05d.png")]
        done = subprocess.run(cmd, capture_output=True, text=True)
        if done.returncode:
            shutil.rmtree(tmp, ignore_errors=True)
            raise SystemExit(f"ffmpeg 抽帧失败：{done.stderr.strip()}")
        return sorted(tmp.glob("f_*.png")), tmp
    raise SystemExit(f"不支持的输入：{source}")


def cmd_vision_learn(args, settings: Settings, catalog: Catalog, stats: TftStats | None) -> int:
    """从云顶对局录像或截图目录批量抽库：优先取备战期与开打前约 0.5 秒干净帧，再结合面板与零 OCR 羁绊抽高置信样本。"""
    from PIL import Image, ImageOps

    embedder, gallery, gal_path = load_vision(catalog, settings)
    if not embedder.available():
        raise SystemExit("视觉模型未就绪：请先确保已安装 onnxruntime/numpy 并具备 dinov2_small_q8.onnx")
    if args.reset:
        gallery.clear_user_samples()
    out_path = Path(args.out) if args.out else gal_path
    tpl = resolve_templates(catalog, settings, getattr(args, "icons", None))
    images, tmp_dir = _iter_images(Path(args.source), args.fps)
    added = scanned = prep_frames = matched_frames = 0
    try:
        raw_scans: list[tuple[Path, BoardScan]] = []
        for path in images:
            scanned += 1
            with Image.open(path) as im:
                raw_scans.append((path, scan_board(im.convert("RGB"), tpl)))
        ordered = prioritize_scanned_frames(raw_scans)
        for pri, _path, raw in ordered:
            is_scout = (not raw.team_a) and bool(raw.team_b)
            slots = raw.team_b if is_scout else raw.team_a
            if not slots:
                continue
            has_panel = (not is_scout) and len(raw.panel_units) >= len(slots)
            has_prep_traits = pri <= 1 and len(raw.traits) >= 3
            if not (has_panel or has_prep_traits):
                continue
            if pri <= 1:
                prep_frames += 1
            matched_frames += 1
            bodies = [s.body for s in slots]
            feats = embedder.embed(bodies)
            feats_flip = embedder.embed([ImageOps.mirror(b) if b is not None else None for b in bodies])
            matches = gallery.match_pairs(feats, feats_flip, top_k=5) if len(gallery) else [VisualMatch() for _ in slots]
            raw_slots = [RawSlot(s.row, s.col, s.star, s.items, m.candidates, m.confident) for s, m in zip(slots, matches)]
            inferred = infer_match(
                catalog,
                stats,
                stage=raw.stage,
                slots_a=() if is_scout else raw_slots,
                slots_b=raw_slots if is_scout else (),
                panel_units=() if is_scout else [RawPanelUnit(p.unit_id, p.star) for p in raw.panel_units],
                raw_traits=raw.traits,
            )
            units = inferred.team_b.units if is_scout else inferred.team_a.units
            metas = inferred.meta_b if is_scout else inferred.meta_a
            allowed = ("panel", "panel+visual") if has_panel else ("traits+visual", "visual")
            for u, meta, feat in zip(units, metas, feats):
                if feat is not None and meta.confident and meta.source in allowed:
                    if gallery.add(u.unit_id, feat, source="video"):
                        added += 1
    finally:
        if tmp_dir is not None:
            shutil.rmtree(tmp_dir, ignore_errors=True)
    if added or args.reset:
        gallery.save(out_path)
    units_n, samples_n = gallery.stats()
    print(
        f"扫描 {scanned} 帧（备战/开打前优先 {prep_frames} 帧，高置信可用 {matched_frames} 帧），"
        f"新入库 {added} 张；当前样本库 {units_n} 个弈子 / {samples_n} 张 → {out_path}"
    )
    return 0
