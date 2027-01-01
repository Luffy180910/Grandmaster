"""云顶棋盘离线读屏：从单张对局画面中提取双方弈子站位、星级、装备图标、羁绊数与右侧伤害面板头像。

位置与色值照国服 S19 真机录像（1280×720）实测校准，其他分辨率按 16:9 缩放对齐。
只依赖 Pillow（以及可选的已有 OCR 引擎读左侧羁绊名），不碰游戏进程内存、不联网。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from grandmaster.geometry import Rect
from grandmaster.vision.tft import cards, hud

REF_W, REF_H = 1280, 720
CENTER_X = 644.0

# 8×7 棋盘各行血条中心在 1280×720 下的透视坐标（global_y = 0..7：0~3 为敌方，4~7 为己方）
# (y_bar, col_pitch, even_shift_half_hex)
ROW_GEOM: tuple[tuple[float, float, bool], ...] = (
    (78.0, 67.0, True),    # global y=0 (敌方后排 local row=3)
    (116.0, 70.0, False),  # global y=1 (敌方 local row=2)
    (158.0, 73.0, True),   # global y=2 (敌方 local row=1)
    (200.0, 76.0, False),  # global y=3 (敌方前排 local row=0)
    (240.0, 79.0, True),   # global y=4 (己方前排 local row=0)
    (284.0, 82.0, False),  # global y=5 (己方 local row=1)
    (334.0, 85.5, True),   # global y=6 (己方 local row=2)
    (392.0, 88.5, False),  # global y=7 (己方后排 local row=3)
)

BOARD_X0, BOARD_X1 = 240, 1040
BOARD_Y0, BOARD_Y1 = 40, 446  # y >= 446 为备战席，不计入上场弈子
MIN_BAR_W, MAX_BAR_W = 37, 54  # 720p 下己方约 42px、敌方 1080p 缩放后可达 50px，小小英雄约 64px
MIN_DAMAGED_HP_W = 16  # 刚开打轻微掉血或带护盾时，纯绿/纯红段至少这么宽才尝试按护盾/空血槽补全

BODY_HALF_W = 32  # 血条中心左右各裁 32px（720p 比例，共 64×72，避开血条和装备行）
BODY_Y0, BODY_Y1 = 22, 94

ITEM_SLOT_DX = (-6, 11, 28)  # 3 件装备在血条下方相对 bx 的偏移
ITEM_DY = (7, 8, 9)
ITEM_SZ = 15
ITEM_STRONG = 0.70  # 高于此直接认出
ITEM_BORDER_MIN = 0.62  # 配深色边框时放宽到此

DMG_X, DMG_Y0, DMG_STEP, DMG_SZ = 1170, 224.0, 32.6, 22
DMG_MIN_SCORE = 0.54


@dataclass(frozen=True)
class DetectedSlot:
    """在棋盘上认出的一个弈子槽位（不含具体弈子名，由 engine 层综合推断）。"""

    team: str  # "a" 己方绿条 / "b" 敌方红条
    row: int  # 己方视角 0..3（0=前排，3=后排）
    col: int  # 己方视角 0..6（0=左，6=右）
    star: int  # 1 / 2 / 3
    items: tuple[str, ...] = ()
    bar_x: int = 0
    bar_y: int = 0
    body: object = None  # 原生分辨率下按比例裁出的 3D 弈子身体图（PIL.Image | None）


@dataclass(frozen=True)
class PanelUnit:
    """右侧伤害面板里按 2D 头像直接认出的弈子。"""

    unit_id: str
    star: int
    score: float


@dataclass(frozen=True)
class BoardScan:
    """单张截屏的离线识别结果。"""

    stage: str
    team_a: tuple[DetectedSlot, ...]
    team_b: tuple[DetectedSlot, ...]
    panel_units: tuple[PanelUnit, ...] = ()
    traits: tuple[tuple[str, int], ...] = ()


class IconTemplates:
    """把本地已有的 2D 装备/弈子图标预编码为零均值归一化 RGB 向量，供毫秒级匹配。"""

    def __init__(self, item_icons: Mapping[str, Path], unit_icons: Mapping[str, Path] = ()) -> None:
        from PIL import Image

        self.items: list[tuple[str, tuple[float, ...]]] = []
        for iid, path in sorted(item_icons.items()):
            if path.is_file():
                try:
                    with Image.open(path) as im:
                        self.items.append((iid, _rgb_vec(im, size=14, trim=0.10)))
                except OSError:
                    continue

        self.units: list[tuple[str, tuple[float, ...]]] = []
        for uid, path in sorted(dict(unit_icons).items()):
            if path.is_file():
                try:
                    with Image.open(path) as im:
                        self.units.append((uid, _top_rgb_vec(im, size=18)))
                except OSError:
                    continue


def _rgb_vec(image, size: int = 14, trim: float = 0.10) -> tuple[float, ...]:
    from PIL import Image

    w, h = image.size
    m = max(1, round(min(w, h) * trim))
    crop = image.crop((m, m, max(m + 1, w - m), max(m + 1, h - m))).resize((size, size), Image.BICUBIC).convert("RGB")
    return _normalize_rgb(crop)


def _top_rgb_vec(image, size: int = 18) -> tuple[float, ...]:
    """只取上半部 72%，避开右侧伤害面板头像底部的星级徽章遮挡。"""
    from PIL import Image

    w, h = image.size
    mx, my = max(1, round(w * 0.08)), max(1, round(h * 0.06))
    crop = image.crop((mx, my, max(mx + 1, w - mx), max(my + 1, round(h * 0.72)))).resize((size, size), Image.BICUBIC).convert("RGB")
    return _normalize_rgb(crop)


def _normalize_rgb(image) -> tuple[float, ...]:
    data = list(image.get_flattened_data()) if hasattr(image, "get_flattened_data") else list(image.getdata())
    n = len(data) or 1
    mr = sum(p[0] for p in data) / n
    mg = sum(p[1] for p in data) / n
    mb = sum(p[2] for p in data) / n
    raw: list[float] = []
    sq = 0.0
    for r, g, b in data:
        dr, dg, db = r - mr, g - mg, b - mb
        raw.extend((dr, dg, db))
        sq += dr * dr + dg * dg + db * db
    inv = 1.0 / math.sqrt(sq) if sq > 1e-6 else 0.0
    return tuple(v * inv for v in raw)


def _dot(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    return sum(x * y for x, y in zip(a, b))


def extract_game_frame(image, window: Rect | None = None):
    """按 16:9 裁出游戏画面并保持原生分辨率 RGB，避免高分屏先缩到 720p 糊掉装备与 3D 细节。"""
    if window is not None:
        game = cards.place(window, 0, 0, 1920, 1080)
        box = (
            max(0, game.left - window.left),
            max(0, game.top - window.top),
            min(image.width, game.right - window.left),
            min(image.height, game.bottom - window.top),
        )
        if box[2] > box[0] and box[3] > box[1]:
            image = image.crop(box)
    return image.convert("RGB")


def normalize_frame(image, window: Rect | None = None):
    """按 16:9 游戏画面裁出并缩放到 1280×720 RGB。"""
    from PIL import Image

    rgb = extract_game_frame(image, window)
    return rgb if rgb.size == (REF_W, REF_H) else rgb.resize((REF_W, REF_H), Image.LANCZOS)


def crop_unit_body(native, bx: int, by: int, bar_w: int = 42):
    """以 720p 血条位置为锚点，从原生高分屏画面按比例紧裁 3D 弈子身体（跳过血条和装备行）。"""
    sx, sy = native.width / REF_W, native.height / REF_H
    cx = bx + bar_w / 2.0
    x0 = max(0, round((cx - BODY_HALF_W) * sx))
    y0 = max(0, round((by + BODY_Y0) * sy))
    x1 = min(native.width, round((cx + BODY_HALF_W) * sx))
    y1 = min(native.height, round((by + BODY_Y1) * sy))
    if x1 <= x0 + 4 or y1 <= y0 + 4:
        return None
    return native.crop((x0, y0, x1, y1))


def _mana_dark_at(px, x: int, y: int) -> bool:
    return any(max(px[x, y + dy]) < 80 for dy in (3, 4, 5, 6) if y + dy < REF_H)


def _top_dark_at(px, x: int, y: int) -> bool:
    return any(max(px[x, y - dy]) < 75 for dy in (1, 2, 3) if y - dy >= 0)


def _detect_bars(frame) -> list[tuple[str, int, int, int]]:
    """找棋盘区域内全部弈子血条：(team 'a'|'b', x0, y0, width)，兼容千血粗刻度、护盾微掉血并滤除暖色地板误检。"""
    px = frame.load()
    cands: list[tuple[str, int, int, int]] = []
    for y in range(BOARD_Y0, BOARD_Y1):
        x = BOARD_X0
        while x < BOARD_X1:
            r, g, b = px[x, y]
            is_g = g >= 115 and g - r >= 42 and g - b >= 55 and b <= 95
            is_r = r >= 120 and r - g >= 72 and r - b >= 68 and g <= 70 and b <= 70
            if not (is_g or is_r):
                x += 1
                continue
            team = "a" if is_g else "b"
            x0, gap = x, 0
            while x < BOARD_X1:
                r2, g2, b2 = px[x, y]
                ok = (g2 >= 100 and g2 - r2 >= 32 and g2 - b2 >= 45 and b2 <= 105) if team == "a" else (
                    r2 >= 105 and r2 - g2 >= 60 and r2 - b2 >= 55 and g2 <= 78 and b2 <= 78
                )
                if ok:
                    gap = 0
                    x += 1
                elif gap < 3 and max(r2, g2, b2) < 125:  # 跨过 200/1000 血量粗黑刻度线
                    gap += 1
                    x += 1
                else:
                    x -= gap
                    break
            hp_w = x - x0
            end_x = x
            if MIN_DAMAGED_HP_W <= hp_w < MIN_BAR_W - 1:
                probe = end_x
                limit = min(BOARD_X1, x0 + MAX_BAR_W + 2)
                while probe < limit:
                    r3, g3, b3 = px[probe, y]
                    is_shield = min(r3, g3, b3) >= 145 and max(r3, g3, b3) - min(r3, g3, b3) <= 65
                    is_empty = max(r3, g3, b3) < 75
                    if (is_shield or is_empty) and _mana_dark_at(px, probe, y):
                        probe += 1
                    else:
                        break
                if MIN_BAR_W - 1 <= probe - x0 <= MAX_BAR_W - 1:
                    end_x = probe
                    x = max(x, probe)
            bw = end_x - x0
            if MIN_BAR_W - 1 <= bw <= MAX_BAR_W - 1:
                cols = range(x0 + 2, end_x - 2, 3)
                mana_dark = sum(1 for bx in cols if _mana_dark_at(px, bx, y))
                top_dark = sum(1 for bx in cols if _top_dark_at(px, bx, y))
                if cols and mana_dark / len(cols) >= 0.55 and top_dark / len(cols) >= 0.45:
                    cands.append((team, x0, y, bw))
    merged: list[list] = []
    for team, x0, y, bw in cands:
        for m in merged:
            if m[0] == team and abs(m[1] - x0) <= 8 and abs(m[2] - y) <= 6:
                m[1] = min(m[1], x0)
                m[3] = max(m[3], x0 + bw)
                m[4] = max(m[4], y)
                break
        else:
            merged.append([team, x0, y, x0 + bw, y])
    return [(t, x0, y0, x1 - x0) for t, x0, y0, x1, y1 in merged if MIN_BAR_W <= x1 - x0 <= MAX_BAR_W and y1 - y0 >= 1]


def snap_hex(team: str, cx: float, by: float, used: set[tuple[int, int]], *, bottom_half: bool | None = None) -> tuple[int, int]:
    """把 720p 血条中心投影回 4×7 格（常规敌方按 180° 旋转还原；备战切去侦查对手时红条在下半盘）。"""
    in_bottom = (team == "a") if bottom_half is None else bottom_half
    rows_range = range(4, 8) if in_bottom else range(0, 4)
    scored: list[tuple[float, int, int]] = []
    for gy in rows_range:
        ry, pitch, shifted = ROW_GEOM[gy]
        for gx in range(7):
            hx = CENTER_X + (gx - 3.0 + (0.5 if shifted else 0.0)) * pitch
            dx = (cx - hx) / pitch
            dy = (by - ry) / 46.0
            local_row, local_col = (gy - 4, gx) if in_bottom else (3 - gy, 6 - gx)
            scored.append((dx * dx + dy * dy, local_row, local_col))
    scored.sort(key=lambda item: item[0])
    for _dist, r, c in scored:
        if (r, c) not in used:
            return r, c
    return scored[0][1], scored[0][2]


def _detect_star(frame, bx: int, by: int, native=None) -> int:
    """按原生分辨率血条左侧徽章色域区分 3★ 金菱形、2★ 冰银蓝菱形与 1★ 铜三角。"""
    src = native if native is not None and native.size != (REF_W, REF_H) else frame
    sx, sy = src.width / REF_W, src.height / REF_H
    area = sx * sy
    px = src.load()
    x0, x1 = max(0, round((bx - 15) * sx)), max(0, round((bx - 1) * sx))
    y0, y1 = max(0, round((by - 4) * sy)), min(src.height, round((by + 10) * sy))
    gold = silver = 0
    for y in range(y0, y1):
        for x in range(x0, x1):
            r, g, b = px[x, y]
            if r > 180 and g > 140 and b < 95 and r - b > 80:
                gold += 1
            elif r >= 110 and g >= 135 and b >= 145 and b - r >= -15 and max(r, g, b) - min(r, g, b) <= 75:
                silver += 1
    need = max(12, round(16 * area))
    if gold >= need:
        return 3
    if silver >= need:
        return 2
    return 1


def _border_darkness(frame, x0: int, y0: int, sz: int) -> float:
    px = frame.load()
    pts = [
        *(px[x, y] for x in range(max(0, x0), min(REF_W, x0 + sz)) for y in (y0 - 1, y0 + sz) if 0 <= y < REF_H),
        *(px[x, y] for y in range(max(0, y0), min(REF_H, y0 + sz)) for x in (x0 - 1, x0 + sz) if 0 <= x < REF_W),
    ]
    return sum(1 for r, g, b in pts if max(r, g, b) < 70) / max(1, len(pts))


def _detect_items(frame, bx: int, by: int, templates: IconTemplates, native=None) -> tuple[str, ...]:
    """识别血条下方 0~3 件装备图标；高分屏时直接从原生画面裁切以保清晰度。"""
    if not templates.items or by + 26 >= REF_H:
        return ()
    src = native if native is not None and native.size != (REF_W, REF_H) else frame
    sx, sy = src.width / REF_W, src.height / REF_H
    found: list[str] = []
    for slot, base_dx in enumerate(ITEM_SLOT_DX):
        dxs = (base_dx - 2, base_dx - 1, base_dx, base_dx + 1, -1, 0) if slot == 0 else (base_dx - 1, base_dx, base_dx + 1)
        best_sc, best_id, best_dark = -1.0, "", 0.0
        for dy in ITEM_DY:
            y0 = by + dy
            for dx in dxs:
                x0 = bx + dx
                if x0 < 1 or x0 + ITEM_SZ >= REF_W - 1:
                    continue
                dark = _border_darkness(frame, x0, y0, ITEM_SZ)
                if dark < 0.12:
                    continue
                box = (round(x0 * sx), round(y0 * sy), round((x0 + ITEM_SZ) * sx), round((y0 + ITEM_SZ) * sy))
                v = _rgb_vec(src.crop(box), size=14, trim=0.10)
                for iid, tv in templates.items:
                    sc = _dot(v, tv)
                    if sc > best_sc:
                        best_sc, best_id, best_dark = sc, iid, dark
        if best_id and (best_sc >= 0.76 or (best_sc >= ITEM_STRONG and best_dark >= 0.25) or (best_sc >= ITEM_BORDER_MIN and best_dark >= 0.45)):
            found.append(best_id)
    return tuple(found)


def _read_damage_panel(frame, templates: IconTemplates) -> tuple[PanelUnit, ...]:
    """若右侧伤害面板处于展开状态，按 2D 头像直接认出场上弈子和星级。"""
    if not templates.units:
        return ()
    # 先看右侧伤害面板区域是否偏暗（展开时背景为深灰黑，否则是亮色游戏地图或玩家列表）
    px = frame.load()
    panel_dark = sum(
        1 for y in range(215, 360, 12) for x in range(1200, 1265, 10) if max(px[x, y]) < 65
    )
    if panel_dark < 45:
        return ()
    out: list[PanelUnit] = []
    for row in range(10):
        y_est = round(DMG_Y0 + row * DMG_STEP)
        if y_est + DMG_SZ + 2 >= REF_H:
            break
        best_sc, best_id, best_xy = -1.0, "", (DMG_X, y_est)
        for dy in (-2, -1, 0, 1, 2):
            for dx in (-1, 0, 1):
                x0, y0 = DMG_X + dx, y_est + dy
                v = _top_rgb_vec(frame.crop((x0, y0, x0 + DMG_SZ, y0 + DMG_SZ)), size=18)
                for uid, tv in templates.units:
                    sc = _dot(v, tv)
                    if sc > best_sc:
                        best_sc, best_id, best_xy = sc, uid, (x0, y0)
        if best_sc < DMG_MIN_SCORE:
            if row >= 1:
                break
            continue
        x0, y0 = best_xy
        # 只看头像最底部的星级小徽章区域（y+17..y+23, x+4..x+18）
        strip = frame.crop((x0 + 4, y0 + 17, x0 + 18, min(REF_H, y0 + 23)))
        sdata = list(strip.get_flattened_data()) if hasattr(strip, "get_flattened_data") else list(strip.getdata())
        silver = sum(1 for r, g, b in sdata if r > 155 and g > 155 and b > 155 and max(r, g, b) - min(r, g, b) < 35)
        gold = sum(1 for r, g, b in sdata if r > 180 and g > 140 and b < 90)
        star = 3 if gold >= 10 else (2 if silver >= 9 else 1)
        out.append(PanelUnit(best_id, star, best_sc))
    return tuple(out)


def _read_traits(frame, ocr, native=None) -> tuple[tuple[str, int], ...]:
    """可选：有 OCR 引擎时从原生高分屏读取左侧羁绊栏的名称和激活人数。"""
    if ocr is None:
        return ()
    src = native if native is not None and native.size != (REF_W, REF_H) else frame
    sx, sy = src.width / REF_W, src.height / REF_H
    crop = src.crop((round(68 * sx), round(170 * sy), round(156 * sx), round(520 * sy)))
    try:
        lines = ocr.recognize(crop)
    except Exception:
        return ()
    out: list[tuple[str, int]] = []
    for ln in lines:
        text = ln.text.strip()
        if not text or not any("\u4e00" <= ch <= "\u9fff" or ch.isalpha() for ch in text):
            continue
        cy = 170 + (ln.box.y + ln.box.h / 2) / sy
        num_crop = frame.crop((68, max(0, round(cy - 10)), 90, min(REF_H, round(cy + 12))))
        marks = hud.read_marks(num_crop, 1.0)
        digits = "".join(m.char for m in marks if m.char.isdigit())
        count = int(digits) if digits else 1
        out.append((text, count))
    return tuple(out)


def scan_board(
    image,
    templates: IconTemplates,
    *,
    window: Rect | None = None,
    ocr=None,
) -> BoardScan:
    """分析一张云顶截屏，提取回合号、双方盘面槽位（站位/星级/装备/3D身体裁图）、伤害面板头像与左侧羁绊。"""
    from PIL import Image

    native = extract_game_frame(image, window)
    frame = native if native.size == (REF_W, REF_H) else native.resize((REF_W, REF_H), Image.LANCZOS)
    win720 = Rect(0, 0, REF_W, REF_H)
    parsed_hud = hud.HudReader(lambda r: frame.crop((r.left, r.top, r.right, r.bottom))).look(win720)
    stage = parsed_hud.stage if parsed_hud else ""

    raw_bars = _detect_bars(frame)
    has_a = any(t == "a" for t, *_ in raw_bars)
    b_ys = [by for t, _, by, _ in raw_bars if t == "b"]
    # 备战切去侦查对手棋盘时，只有敌方红条且位于屏幕下半盘（y >= 215）
    scouting_enemy = (not has_a) and bool(b_ys) and (sum(b_ys) / len(b_ys) >= 215.0)

    used_a: set[tuple[int, int]] = set()
    used_b: set[tuple[int, int]] = set()
    slots_a: list[DetectedSlot] = []
    slots_b: list[DetectedSlot] = []

    for team, bx, by, bw in sorted(raw_bars, key=lambda t: (t[0], t[2], t[1])):
        used = used_a if team == "a" else used_b
        bottom = True if (team == "a" or scouting_enemy) else False
        row, col = snap_hex(team, bx + bw / 2.0, float(by), used, bottom_half=bottom)
        used.add((row, col))
        star = _detect_star(frame, bx, by, native=native)
        items = _detect_items(frame, bx, by, templates, native=native)
        body = crop_unit_body(native, bx, by, bw)
        slot = DetectedSlot(team, row, col, star, items, bx, by, body=body)
        (slots_a if team == "a" else slots_b).append(slot)

    panel_units = _read_damage_panel(frame, templates)
    traits = _read_traits(frame, ocr, native=native)
    return BoardScan(stage, tuple(slots_a), tuple(slots_b), panel_units, traits)
