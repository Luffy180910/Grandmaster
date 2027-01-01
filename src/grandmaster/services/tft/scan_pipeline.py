"""云顶离线读屏管线与视觉资产缓存：统一管理 3D 编码器、Few-shot 样本库、图标模板与单帧识盘。"""

from __future__ import annotations

from pathlib import Path

from grandmaster.config import Settings
from grandmaster.data.bundled import bundled_icons_dir, bundled_tft_gallery, bundled_tft_vision_model
from grandmaster.data.tft.model import Catalog
from grandmaster.data.tft.stats import TftStats
from grandmaster.engine.tft.board_infer import InferredMatch, RawPanelUnit, RawSlot, infer_match
from grandmaster.services.tft.capture_extras import embed_board_and_bench, resolve_icon_paths
from grandmaster.system.windows import find_game_window
from grandmaster.vision.capture import grab, primary_monitor
from grandmaster.vision.tft.bench_shop import scan_bench, scan_shop
from grandmaster.vision.tft.board import DetectedSlot, IconTemplates, extract_game_frame, normalize_frame, scan_board
from grandmaster.vision.tft.embedder import MODEL_FILE, BoardEmbedder, UnitFeature, resolve_model_path
from grandmaster.vision.tft.gallery import UnitGallery
from grandmaster.vision.tft.lobby import read_lobby_snapshot


class ScanAssets:
    """按赛季懒加载并复用 3D 编码器、Few-shot 样本库与图标模板。"""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._tpl_key: tuple[str, str, int, int] | None = None
        self._templates: IconTemplates | None = None
        self._embedder: BoardEmbedder | None = None
        self._gallery_set: int | None = None
        self._gallery: UnitGallery | None = None

    def embedder(self) -> BoardEmbedder:
        if self._embedder is None:
            model = resolve_model_path([
                bundled_tft_vision_model(),
                self.settings.resolved_data_dir() / "tft" / "models" / MODEL_FILE,
            ])
            self._embedder = BoardEmbedder(model)
        return self._embedder

    def gallery_path(self, set_no: int | None) -> Path:
        return self.settings.resolved_data_dir() / "tft" / "vision" / f"gallery_s{set_no or 0}.npz"

    def gallery(self, set_no: int | None) -> UnitGallery:
        if self._gallery is None or self._gallery_set != set_no:
            self._gallery_set = set_no
            self._gallery = UnitGallery.load(self.gallery_path(set_no), bundled_tft_gallery(set_no))
        return self._gallery

    def templates(self, catalog: Catalog) -> IconTemplates:
        key = (catalog.season, catalog.patch, len(catalog.items), len(catalog.traits))
        if key != self._tpl_key or self._templates is None:
            dirs = [d for d in (bundled_icons_dir(), self.settings.resolved_data_dir() / "icons") if d is not None]
            self._tpl_key = key
            self._templates = IconTemplates(
                resolve_icon_paths(dirs, {it.id: it.icon for it in catalog.items.values()}),
                resolve_icon_paths(dirs, {u.id: u.icon for u in catalog.units.values()}),
                resolve_icon_paths(dirs, {t.id: t.icon for t in catalog.traits.values()}),
            )
        return self._templates

    def vision_status(self, catalog: Catalog | None) -> tuple[bool, int, int]:
        emb = self.embedder()
        if catalog is None:
            return emb.available(), 0, 0
        units, total = self.gallery(catalog.set_no).stats()
        return emb.available(), units, total

    def confirm_unit(self, catalog: Catalog, feat: UnitFeature, unit_id: str) -> bool:
        gal = self.gallery(catalog.set_no)
        changed = gal.add(unit_id, feat, source="manual")
        if changed:
            gal.save(self.gallery_path(catalog.set_no))
        return changed


def _auto_learn_from_panel(
    assets: ScanAssets,
    catalog: Catalog,
    gallery: UnitGallery,
    panel_units,
    inferred: InferredMatch,
    feats_a: list[UnitFeature | None],
) -> int:
    if not panel_units or len(panel_units) < len(inferred.team_a.units) or not feats_a:
        return 0
    added = 0
    for u, meta, feat in zip(inferred.team_a.units, inferred.meta_a, feats_a):
        if feat is not None and meta.confident and meta.source.startswith("panel"):
            if gallery.add(u.unit_id, feat, source="panel"):
                added += 1
    if added:
        gallery.save(assets.gallery_path(catalog.set_no))
    return added


def _build_feature_map(
    target: str,
    inferred: InferredMatch,
    feats_a: list[UnitFeature | None],
    feats_b: list[UnitFeature | None],
) -> dict[tuple[str, int, int], UnitFeature]:
    out: dict[tuple[str, int, int], UnitFeature] = {}
    if target == "enemy" or target.startswith("enemy"):
        units = inferred.team_a.units or inferred.team_b.units
        feats = feats_a if inferred.team_a.units else feats_b
        for u, f in zip(units, feats):
            if f is not None:
                out[("b", u.row, u.col)] = f
    else:
        for side, units, feats in (("a", inferred.team_a.units, feats_a), ("b", inferred.team_b.units, feats_b)):
            for u, f in zip(units, feats):
                if f is not None:
                    out[(side, u.row, u.col)] = f
    return out


def run_board_scan(
    assets: ScanAssets,
    catalog: Catalog,
    stats: TftStats | None,
    *,
    target: str,
    ocr: object | None,
    image=None,
    image_path: Path | None = None,
) -> tuple[InferredMatch | None, str, dict[tuple[str, int, int], UnitFeature], dict]:
    """在后台线程执行一次完整离线读屏：抓帧 → 盘面/备战席/商店/8家榜单 → 3D 检索 → 联合求解。"""
    from PIL import Image

    img = image
    win = None
    if img is None and image_path is not None:
        with Image.open(image_path) as loaded:
            img = loaded.convert("RGB")
    elif img is None:
        win = find_game_window() or primary_monitor()
        img = grab(win)

    templates = assets.templates(catalog)
    raw = scan_board(img, templates, window=win, ocr=ocr)
    if not raw.team_a and not raw.team_b:
        return None, "画面里没有看到云顶棋盘上的弈子血条，请在备战或刚开打时识别", {}, {}

    native_img = extract_game_frame(img, win)
    norm_img = normalize_frame(native_img)
    bench_raw = scan_bench(norm_img, native=native_img)
    shop_cards = scan_shop(norm_img, templates.traits, catalog, native=native_img) if templates.traits else ()
    lobby = read_lobby_snapshot(norm_img, native=native_img)

    all_slots: list[DetectedSlot] = [*raw.team_a, *raw.team_b]
    gallery = assets.gallery(catalog.set_no)
    feats, matches, bench_units = embed_board_and_bench(all_slots, bench_raw, assets.embedder(), gallery)
    na_raw = len(raw.team_a)
    feats_a, feats_b = feats[:na_raw], feats[na_raw:]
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

    learned = _auto_learn_from_panel(assets, catalog, gallery, raw.panel_units, inferred, feats_a)
    feat_map = _build_feature_map(target, inferred, feats_a, feats_b)
    scan_meta = {"bench": bench_units, "shop": tuple(c.unit_id for c in shop_cards), "lobby": lobby}

    na, nb = len(inferred.team_a.units), len(inferred.team_b.units)
    unsure = sum(1 for m in (*inferred.meta_a, *inferred.meta_b) if not m.confident)
    note = (
        f"已从画面识别对手 {na or nb} 名弈子" if (target == "enemy" or target.startswith("enemy"))
        else (f"已从画面识别己方 {na} 人、敌方 {nb} 人" if (na and nb) else f"已从画面识别己方 {na} 人")
    )
    if unsure:
        note += f"（{unsure} 处标黄待确认，点选即可教会视觉库）"
    if learned:
        note += f" · 自动记入 {learned} 张样本"
    return inferred, note, feat_map, scan_meta
