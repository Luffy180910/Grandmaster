"""单帧云顶附加采集提取器：一次抓帧同步读出 8 家等级/连胜、商店 5 卡、备战席人数、左栏羁绊与右侧伤害条。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from grandmaster.data.icon_urls import icon_file_name
from grandmaster.data.tft.model import Catalog
from grandmaster.vision.tft.bench_shop import BenchSlot, scan_bench, scan_shop
from grandmaster.vision.tft.board import DetectedSlot, IconTemplates, _read_damage_panel, normalize_frame
from grandmaster.vision.tft.damage_panel import is_damage_panel_open, read_damage_entries
from grandmaster.vision.tft.gallery import VisualMatch
from grandmaster.vision.tft.lobby import LobbySnapshot, read_lobby_snapshot
from grandmaster.vision.tft.traits import read_traits_zero_ocr


def resolve_icon_paths(dirs: list[Path], urls: Mapping[str, str]) -> dict[str, Path]:
    """按候选目录优先顺序解析官方图标本地文件路径。"""
    out: dict[str, Path] = {}
    for key, url in urls.items():
        if not url:
            continue
        fname = icon_file_name(url)
        for d in dirs:
            if (p := d / fname).is_file():
                out[key] = p
                break
    return out


def embed_board_and_bench(
    slots: list[DetectedSlot],
    bench: tuple[BenchSlot, ...],
    embedder,
    gallery,
) -> tuple[list, list[VisualMatch], tuple[tuple[str, int], ...]]:
    """把棋盘与备战席 3D 裁图合并到一次批量推理中，返回棋盘特征、棋盘匹配和高置信备战席弈子。"""
    from PIL import ImageOps

    bodies = [s.body for s in slots] + [b.body for b in bench]
    if embedder.available() and bodies:
        feats_all = embedder.embed(bodies)
        flips_all = embedder.embed([ImageOps.mirror(b) if b is not None else None for b in bodies])
    else:
        feats_all = flips_all = [None] * len(bodies)
    matches_all = gallery.match_pairs(feats_all, flips_all, top_k=5) if len(gallery) else [VisualMatch() for _ in bodies]
    n = len(slots)
    bench_units = tuple(
        (m.candidates[0][0], b.star)
        for b, m in zip(bench, matches_all[n:])
        if m.confident and m.candidates
    )
    return feats_all[:n], matches_all[:n], bench_units


@dataclass(frozen=True)
class CaptureExtras:
    """后台采集与双两星监听复用的轻量单帧元数据（纯数值/官方 ID，不含任何玩家昵称）。"""

    lobby: LobbySnapshot
    shop: tuple[str, ...] = ()
    bench_count: int = 0
    traits: tuple[tuple[str, int], ...] = ()
    damage_panel: tuple[dict[str, object], ...] = ()


def extract_capture_extras(
    native_frame,
    catalog: Catalog | None,
    templates: IconTemplates | None,
    *,
    norm_frame=None,
) -> CaptureExtras:
    """从一帧原始游戏截屏中零 OCR 提取全场等级、连胜、商店、备战席、左栏羁绊与伤害面板条。"""
    frame = norm_frame if norm_frame is not None else normalize_frame(native_frame)
    lobby = read_lobby_snapshot(frame, native=native_frame)
    bench_count = len(scan_bench(frame, native=native_frame))
    shop: tuple[str, ...] = ()
    traits: tuple[tuple[str, int], ...] = ()
    damage_panel: tuple[dict[str, object], ...] = ()

    if templates is not None:
        if templates.traits:
            traits = read_traits_zero_ocr(frame, templates.traits, native=native_frame)
            if catalog is not None:
                shop = tuple(c.unit_id for c in scan_shop(frame, templates.traits, catalog, native=native_frame))
        if templates.units and is_damage_panel_open(frame):
            panel_units = _read_damage_panel(frame, templates)
            if panel_units:
                damage_panel = tuple(e.to_dict() for e in read_damage_entries(frame, panel_units))

    return CaptureExtras(
        lobby=lobby,
        shop=shop,
        bench_count=bench_count,
        traits=traits,
        damage_panel=damage_panel,
    )
