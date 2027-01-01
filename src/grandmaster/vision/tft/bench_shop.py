"""云顶底部 5 张商店卡零 OCR 识别与 9 格备战席占位/身体裁图：纯 Pillow，零 Qt、零内存读取。

商店 5 张卡通过左侧 2～3 枚官方羁绊剪影图标 + 卡片费用色条直接唯一反查弈子（S19 94/94 零碰撞、零 OCR）；
备战席弈子在游戏里不显示血条，改按 9 格固定透视台面裁切并做前景对比度/边缘能量判定，再交由 3D 视觉库检索。
"""

from __future__ import annotations

from dataclasses import dataclass
from operator import mul

from grandmaster.vision.tft.traits import TPL_SIZE, TraitTemplates, _gray_vec

REF_W, REF_H = 1920.0, 1080.0

# 1080p 下 5 张商店卡基准几何（实测隔距 201.5px，左侧羁绊图标 16×16，垂直间距 26px）
SHOP_X0 = 493.0
SHOP_PITCH = 201.5
SHOP_ICON_YS = (964.0, 990.0, 1016.0)
SHOP_ICON_BOX = 16.0
SHOP_MIN_SCORE = 0.68

# 1080p 下 9 格备战席中心坐标（对应 720p y ≈ 495，底部 9 块固定石板）
BENCH_CENTERS_1080: tuple[tuple[float, float], ...] = (
    (430.0, 748.0),
    (548.0, 748.0),
    (666.0, 748.0),
    (784.0, 748.0),
    (902.0, 748.0),
    (1020.0, 748.0),
    (1138.0, 748.0),
    (1256.0, 748.0),
    (1374.0, 748.0),
)
BENCH_CROP_W, BENCH_CROP_H = 96.0, 108.0  # 与 board.crop_unit_body 同尺寸比例（720p 64×72）
BENCH_EDGE_MIN = 6.2  # 真机空石板 0.8~2.8、站立 3D 弈子 9.1~12.3，留足安全间隔


@dataclass(frozen=True)
class ShopCard:
    """底部商店认出的一张未购弈子卡。"""

    slot: int  # 0..4
    unit_id: str
    cost: int
    traits: tuple[str, ...]
    score: float


@dataclass(frozen=True)
class BenchSlot:
    """备战席上检测到有 3D 模型站立的一个格子。"""

    slot: int  # 0..8
    star: int  # 1 / 2 / 3（无明显 2★/3★ 亮光时默认 1）
    body: object = None  # PIL.Image | None


def _detect_card_cost(src_rgb, slot_i: int) -> int:
    """根据商店卡底部边框色相区分 1 灰 / 2 绿 / 3 蓝 / 4 紫 / 5 金费用。"""
    sx, sy = src_rgb.width / REF_W, src_rgb.height / REF_H
    cx = (481.0 + slot_i * SHOP_PITCH + 95.0) * sx
    x0, x1 = max(0, round(cx - 75 * sx)), min(src_rgb.width, round(cx + 75 * sx))
    y0, y1 = max(0, round(1044 * sy)), min(src_rgb.height, round(1072 * sy))
    if x1 <= x0 + 2 or y1 <= y0 + 2:
        return 1
    px = src_rgb.load()
    sr = sg = sb = n = 0
    step = max(2, round(2 * sx))
    for y in range(y0, y1, step):
        for x in range(x0, x1, step):
            r, g, b = px[x, y]
            sr += r
            sg += g
            sb += b
            n += 1
    if not n:
        return 1
    r, g, b = sr / n, sg / n, sb / n
    if g > r + 15 and g > b + 5:
        return 2
    if b > r + 20 and b > g:
        return 3
    if r > g + 15 and b > g + 15:
        return 4
    if r > b + 25 and g > b + 15:
        return 5
    return 1


def scan_shop(frame, templates: TraitTemplates, catalog, *, native=None) -> tuple[ShopCard, ...]:
    """零 OCR 扫描底部 5 张商店卡：通过左侧 2～3 枚羁绊图标 + 费用色精确反查弈子。"""
    if not templates or not catalog.units:
        return ()
    src = native if native is not None and native.size != (1280, 720) else frame
    sx, sy = src.width / REF_W, src.height / REF_H
    gray = src.convert("L")
    box_w = max(8, round(SHOP_ICON_BOX * sx))
    box_h = max(8, round(SHOP_ICON_BOX * sy))
    step = max(1, round(sx))
    entries = templates.entries

    by_cost_traits: dict[tuple[int, frozenset[str]], str] = {}
    by_traits: dict[frozenset[str], list[str]] = {}
    for u in catalog.units.values():
        key = frozenset(u.traits)
        by_cost_traits[(u.cost, key)] = u.id
        by_traits.setdefault(key, []).append(u.id)

    found: list[ShopCard] = []
    for slot_i in range(5):
        x_base = round((SHOP_X0 + slot_i * SHOP_PITCH) * sx)
        matched_tids: list[str] = []
        matched_scores: list[float] = []
        for y_ref in SHOP_ICON_YS:
            y_base = round(y_ref * sy)
            best_sc, best_tid = 0.0, ""
            for dy in (-2 * step, -step, 0, step, 2 * step):
                for dx in (-2 * step, -step, 0, step, 2 * step):
                    x0, y0 = x_base + dx, y_base + dy
                    if x0 < 0 or y0 < 0 or x0 + box_w > src.width or y0 + box_h > src.height:
                        continue
                    pv = _gray_vec(gray.crop((x0, y0, x0 + box_w, y0 + box_h)), TPL_SIZE)
                    if pv is None:
                        continue
                    for tid, tv in entries:
                        sc = sum(map(mul, pv, tv))
                        if sc > best_sc:
                            best_sc, best_tid = sc, tid
            if best_tid and best_sc >= SHOP_MIN_SCORE and best_tid not in matched_tids:
                matched_tids.append(best_tid)
                matched_scores.append(best_sc)
        if not matched_tids:
            continue
        cost = _detect_card_cost(src, slot_i)
        tset = frozenset(matched_tids)
        uid = by_cost_traits.get((cost, tset))
        if uid is None:
            cands = by_traits.get(tset, ())
            uid = cands[0] if len(cands) == 1 else None
        if uid is not None:
            avg_sc = sum(matched_scores) / len(matched_scores)
            found.append(ShopCard(slot_i, uid, catalog.units[uid].cost, tuple(matched_tids), round(avg_sc, 3)))
    return tuple(found)


def _patch_edge_energy(crop) -> float:
    """估算备战席中心小窗的局部梯度能量，区分空石板与站立的 3D 弈子。"""
    w, h = crop.size
    inner = crop.crop((w // 4, h // 5, w * 3 // 4, h * 4 // 5)).convert("L")
    iw, ih = inner.size
    if iw < 4 or ih < 4:
        return 0.0
    px = inner.load()
    acc = n = 0
    for y in range(0, ih - 1, 2):
        for x in range(0, iw - 1, 2):
            v = px[x, y]
            acc += abs(v - px[x + 1, y]) + abs(v - px[x, y + 1])
            n += 2
    return acc / max(1, n)


def _bench_star_hint(crop) -> int:
    """粗略检查备战席弈子脚底/头顶是否有 2★ 冰银或 3★ 亮金升星光环。"""
    w, h = crop.size
    px = crop.load()
    gold = silver = 0
    for y in range(0, max(1, h // 4), 2):
        for x in range(w // 5, w * 4 // 5, 2):
            r, g, b = px[x, y]
            if r > 205 and g > 165 and b < 85 and r - b > 105:
                gold += 1
            elif r >= 155 and g >= 185 and b >= 205 and b - r >= 10:
                silver += 1
    if gold >= 24:
        return 3
    if silver >= 24:
        return 2
    return 1


def scan_bench(frame, *, native=None) -> tuple[BenchSlot, ...]:
    """扫描底部 9 格备战席，返回检测到有弈子站立的格子与原生 3D 裁图（供 DINOv2 检索）。"""
    src = native if native is not None and native.size != (1280, 720) else frame
    sx, sy = src.width / REF_W, src.height / REF_H
    hw, hh = BENCH_CROP_W * 0.5 * sx, BENCH_CROP_H * 0.5 * sy
    out: list[BenchSlot] = []
    for idx, (cx_ref, cy_ref) in enumerate(BENCH_CENTERS_1080):
        cx, cy = cx_ref * sx, cy_ref * sy
        x0, y0 = max(0, round(cx - hw)), max(0, round(cy - hh))
        x1, y1 = min(src.width, round(cx + hw)), min(src.height, round(cy + hh))
        if x1 <= x0 + 8 or y1 <= y0 + 8:
            continue
        crop = src.crop((x0, y0, x1, y1))
        if _patch_edge_energy(crop) >= BENCH_EDGE_MIN:
            out.append(BenchSlot(slot=idx, star=_bench_star_hint(crop), body=crop))
    return tuple(out)
