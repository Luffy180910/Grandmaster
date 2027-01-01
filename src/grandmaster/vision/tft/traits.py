"""云顶左侧羁绊栏零 OCR 图标模板与人数识别：纯 Pillow + 数学点积，跨平台可用、零 Qt、零内存读取。

坐标与阈值照国服 S19 真机 1080p 与 720p 画面实测校准（7 局全量 55/55 零误报）：
- 左侧羁绊栏固定 9 行（720p 基准首行图标左上角 ``(46.7, 180.7)``，行距 ``35.33``，尺寸 ``16×16``）；
- 已激活羁绊为彩色六角徽章内嵌暗色剪影（与官方透明底图标负相关 ``sc <= -0.70``），右侧圆角框为人数数字；
- 未激活羁绊为暗灰六角徽章内嵌浅色剪影（与官方图标正相关 ``sc >= +0.70``），右侧下方为 ``N / M`` 数字。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from operator import mul
from pathlib import Path
from typing import Mapping

from grandmaster.vision.tft import hud

REF_W, REF_H = 1280.0, 720.0
TPL_SIZE = 20  # 20×20 = 400 维归一化轮廓向量，单帧 9 行 × 49 羁绊耗时 < 5 ms

ICON_X0 = 46.67  # 720p 基准（1080p 下 x=70）
ICON_Y0 = 180.67  # 720p 基准（1080p 下 y=271）
ICON_PITCH = 35.333  # 720p 基准行距（1080p 下 53px）
ICON_BOX = 16.0  # 720p 基准图标宽/高（1080p 下 24px）
MAX_ROWS = 9

MIN_SCORE = 0.68  # 真机激活 0.89~0.96、未激活 0.76~0.90，空槽/弹窗遮挡 <= 0.46
MIN_GAP = 0.06  # 最高与次高绝对相似度差，防相近轮廓误匹配

# 数字框在 720p 下的相对位置（相对本行 icon y0）
ACTIVE_NUM_BOX = (71.5, 1.5, 20.0, 14.0)  # (x0, dy, w, h)
INACTIVE_NUM_BOX = (73.5, 11.0, 11.0, 10.5)
DIGIT_TARGET_H = 15.5
DIGIT_FAR = 0.28
DIGIT_CLEAR = 0.04


@dataclass(frozen=True)
class DetectedTrait:
    """左侧羁绊栏零 OCR 认出的一行羁绊。"""

    trait_id: str
    count: int
    active: bool
    score: float
    row: int


class TraitTemplates:
    """把本地已有的官方羁绊透明底 PNG 图标预编码为零均值单位向量（按 alpha 剪影，无透明度时退回灰度）。"""

    def __init__(self, trait_icons: Mapping[str, Path] = ()) -> None:
        from PIL import Image

        self.entries: list[tuple[str, tuple[float, ...]]] = []
        for tid, path in sorted(dict(trait_icons).items()):
            if not path.is_file():
                continue
            try:
                with Image.open(path) as im:
                    vec = _icon_silhouette_vec(im, TPL_SIZE)
                    if vec is not None:
                        self.entries.append((tid, vec))
            except OSError:
                continue

    def __bool__(self) -> bool:
        return bool(self.entries)

    def __len__(self) -> int:
        return len(self.entries)


def _norm_vec(vals: list[float]) -> tuple[float, ...] | None:
    n = len(vals)
    if not n:
        return None
    mean = sum(vals) / n
    centered = [v - mean for v in vals]
    sq = sum(v * v for v in centered)
    if sq < 1e-6:
        return None
    inv = 1.0 / math.sqrt(sq)
    return tuple(v * inv for v in centered)


def _icon_silhouette_vec(image, size: int = TPL_SIZE) -> tuple[float, ...] | None:
    from PIL import Image

    rgba = image.convert("RGBA").resize((size, size), Image.BICUBIC)
    a = rgba.getchannel("A")
    lo, hi = a.getextrema()
    chan = a if hi - lo >= 40 else rgba.convert("L")
    data = list(chan.get_flattened_data()) if hasattr(chan, "get_flattened_data") else list(chan.getdata())
    return _norm_vec([float(v) for v in data])


def _gray_vec(crop, size: int = TPL_SIZE) -> tuple[float, ...] | None:
    from PIL import Image

    g = crop.resize((size, size), Image.BICUBIC)
    data = list(g.get_flattened_data()) if hasattr(g, "get_flattened_data") else list(g.getdata())
    return _norm_vec([float(v) for v in data])


def _read_count_digit(src_rgb, x0_720: float, y0_720: float, w_720: float, h_720: float) -> int | None:
    """复用 ``hud`` 标准字形模板读取羁绊栏左侧人数数字，支持 1~15（含两位数）。"""
    sx, sy = src_rgb.width / REF_W, src_rgb.height / REF_H
    x0, y0 = max(0, round(x0_720 * sx)), max(0, round(y0_720 * sy))
    x1, y1 = min(src_rgb.width, round((x0_720 + w_720) * sx)), min(src_rgb.height, round((y0_720 + h_720) * sy))
    if x1 <= x0 + 2 or y1 <= y0 + 2:
        return None
    crop = src_rgb.crop((x0, y0, x1, y1))
    low = hud.whiteness(crop, DIGIT_TARGET_H / max(1, crop.height))
    if low is None:
        return None
    shapes = hud._shapes()
    digits: list[str] = []
    for left, right in hud._runs(low):
        side = 1 if right - left > 4 else 0
        bb = low.crop((left + side, 0, right - side, low.height)).point(lambda v: 255 if v > hud.STROKE else 0).getbbox()
        if not bb or not (7 <= bb[3] - bb[1] <= hud.CELL_H):
            continue
        mine = hud.cell(low, left, bb[1], right, bb[3])
        ranked = sorted((hud._apart(mine, sh), i) for i, sh in enumerate(shapes))[:2]
        if ranked[0][0] <= DIGIT_FAR and ranked[1][0] - ranked[0][0] >= DIGIT_CLEAR:
            digits.append(str(ranked[0][1]))
    if not digits:
        return None
    val = int("".join(digits))
    return val if 1 <= val <= 15 else None


def detect_left_traits(frame, templates: TraitTemplates, *, native=None) -> tuple[DetectedTrait, ...]:
    """扫描左侧羁绊栏全部 9 行，返回按行序排列的 ``DetectedTrait`` 列表（完全不依赖 OCR）。"""
    if not templates:
        return ()
    src = native if native is not None and native.size != (int(REF_W), int(REF_H)) else frame
    sx, sy = src.width / REF_W, src.height / REF_H
    gray = src.convert("L")
    box_w = max(8, round(ICON_BOX * sx))
    box_h = max(8, round(ICON_BOX * sy))
    step_x = max(1, round(sx))
    step_y = max(1, round(sy))
    entries = templates.entries

    found: list[DetectedTrait] = []
    seen_ids: set[str] = set()
    for row in range(MAX_ROWS):
        y_base = round((ICON_Y0 + row * ICON_PITCH) * sy)
        x_base = round(ICON_X0 * sx)
        if y_base + box_h + step_y >= src.height:
            break
        best_abs, best_signed, best_id, second_abs, best_y = 0.0, 0.0, "", 0.0, y_base
        for dy in (-step_y, 0, step_y):
            for dx in (-step_x, 0, step_x):
                x0, y0 = x_base + dx, y_base + dy
                if x0 < 0 or y0 < 0 or x0 + box_w > src.width or y0 + box_h > src.height:
                    continue
                pv = _gray_vec(gray.crop((x0, y0, x0 + box_w, y0 + box_h)), TPL_SIZE)
                if pv is None:
                    continue
                top1_abs, top1_signed, top1_id, top2_abs = 0.0, 0.0, "", 0.0
                for tid, tv in entries:
                    sc = sum(map(mul, pv, tv))
                    asc = abs(sc)
                    if asc > top1_abs:
                        top2_abs = top1_abs
                        top1_abs, top1_signed, top1_id = asc, sc, tid
                    elif asc > top2_abs:
                        top2_abs = asc
                if top1_abs > best_abs:
                    best_abs, best_signed, best_id, second_abs, best_y = top1_abs, top1_signed, top1_id, top2_abs, y0

        if not best_id or best_abs < MIN_SCORE or (best_abs - second_abs) < MIN_GAP or best_id in seen_ids:
            continue

        active = best_signed < 0.0
        y720 = best_y / sy
        nx, ndy, nw, nh = ACTIVE_NUM_BOX if active else INACTIVE_NUM_BOX
        cnt = _read_count_digit(src, nx, y720 + ndy, nw, nh)
        if cnt is None:
            if not active:
                cnt = 1
            else:
                continue  # 激活羁绊数字被聊天气泡/弹窗盖住时宁可跳过，绝不猜错人数
        seen_ids.add(best_id)
        found.append(DetectedTrait(best_id, cnt, active, round(best_abs, 3), row))
    return tuple(found)


def read_traits_zero_ocr(frame, templates: TraitTemplates, *, native=None) -> tuple[tuple[str, int], ...]:
    """返回 ``((trait_id, count), ...)``，直接接入 ``board.scan_board`` 与 ``board_infer.resolve_traits``。"""
    return tuple((t.trait_id, t.count) for t in detect_left_traits(frame, templates, native=native))


def read_traits_ocr(frame, ocr, *, native=None) -> tuple[tuple[str, int], ...]:
    """可选兜底：没有羁绊图标模板或个别图标被弹窗遮挡时，用 OCR 读取左侧羁绊栏名称与人数。"""
    if ocr is None:
        return ()
    src = native if native is not None and native.size != (int(REF_W), int(REF_H)) else frame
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
        num_crop = frame.crop((68, max(0, round(cy - 10)), 90, min(int(REF_H), round(cy + 12))))
        marks = hud.read_marks(num_crop, 1.0)
        digits = "".join(m.char for m in marks if m.char.isdigit())
        out.append((text, int(digits) if digits else 1))
    return tuple(out)


def read_left_traits(frame, templates: TraitTemplates, ocr=None, *, native=None) -> tuple[tuple[str, int], ...]:
    """零 OCR 图标模板匹配优先；若同时可用 OCR，合并未被图标覆盖到的文字行。"""
    icon_rows = read_traits_zero_ocr(frame, templates, native=native)
    if ocr is None:
        return icon_rows
    ocr_rows = read_traits_ocr(frame, ocr, native=native)
    return icon_rows + ocr_rows if icon_rows else ocr_rows
