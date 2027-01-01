"""云顶右侧对局播报条识别：检测对手合成 2★/3★ 弈子播报并提取小小英雄头像特征。

坐标与阈值均在国服 S19 1280×720 真机录像（15 分钟 448 帧）上实测标定：
- 仅扫描对手 7 行（跳过第 0 行玩家本人），零 OCR、纯像素与 2D 头像余弦匹配。
- 通过青色升级图标像素数排除「N级!」升级播报，通过星级区域金色像素区分 2★ 与 3★。
- 小小英雄头像向量仅用于内存内跨排位聚类同一对手，绝不落盘。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from grandmaster.geometry import Rect
from grandmaster.vision.tft import hud
from grandmaster.vision.tft.board import REF_H, REF_W, _dot, _rgb_vec, normalize_frame

# 1280×720 下右侧全部 8 名玩家行顶部 y 坐标（自动跳过玩家自己那一行，其余 7 行全扫）
ALL_ROW_YS: tuple[int, ...] = (174, 227, 281, 334, 388, 441, 494, 547)
ROW_YS: tuple[int, ...] = ALL_ROW_YS[1:]  # 兼容旧测试常量（第 1..7 名对手行）

# 播报卡片左侧银白竖边出现范围（静止位置约 x=1078，滑入过程 1074..1102）
TOAST_X_START, TOAST_X_END = 1074, 1102
BORDER_Y0, BORDER_Y1 = 4, 34
BORDER_MIN_PX = 24

# 相对 (found_x, y_est) 的 2D 弈子头像框（22×22）与星级区域
ICON_DX, ICON_DY, ICON_SZ = 8, 12, 22
STAR_DX0, STAR_DY0, STAR_DX1, STAR_DY1 = 33, 23, 74, 35

# 右侧玩家列表中小小英雄圆形头像（与播报同行，用于追踪排位变化后的同一名对手）
AVATAR_X0, AVATAR_DY, AVATAR_SZ = 1241, 5, 24

# 实测零误报阈值（真机 S19 命中得分 0.67..0.94，次高差 0.40..0.60）
CYAN_LEVELUP_MAX = 20
GOLD_STAR3_MIN = 12
MATCH_MIN_SCORE = 0.62
MATCH_MIN_GAP = 0.12


@dataclass(frozen=True)
class SynthesisToast:
    """在右侧播报栏认出的一条对手升星播报。"""

    row_idx: int  # 0..6（对应右侧第 1..7 名对手行）
    unit_id: str
    star: int  # 2 或 3
    score: float
    player_vec: tuple[float, ...] = ()  # 小小英雄头像归一化 RGB 向量（仅驻留内存）


class ToastTemplates:
    """将全部赛季弈子 2D 头像编码为整框零均值归一化 RGB 向量，供播报匹配使用。"""

    def __init__(self, unit_icons: Mapping[str, Path]) -> None:
        from PIL import Image

        self.units: list[tuple[str, tuple[float, ...]]] = []
        for uid, path in sorted(dict(unit_icons).items()):
            if not path.is_file():
                continue
            try:
                with Image.open(path) as im:
                    self.units.append((uid, _rgb_vec(im, size=18, trim=0.05)))
            except OSError:
                continue


def _find_toast_left(px, y_est: int) -> int | None:
    """在对手行左侧搜索银白色播报卡片竖边，未弹出时返回 None。"""
    y0, y1 = max(0, y_est + BORDER_Y0), min(REF_H, y_est + BORDER_Y1)
    for x in range(TOAST_X_START, TOAST_X_END):
        bright = 0
        for y in range(y0, y1):
            r, g, b = px[x, y]
            if r > 165 and g > 165 and b > 165 and abs(r - b) < 45:
                bright += 1
        if bright >= BORDER_MIN_PX:
            return x
    return None


def _is_level_up_icon(crop) -> bool:
    """升级播报（「4级!」等）左侧是青蓝色箭头徽章，弈子头像几乎不含高饱和青色。"""
    data = list(crop.get_flattened_data()) if hasattr(crop, "get_flattened_data") else list(crop.getdata())
    cyan = sum(1 for r, g, b in data if b > 175 and g > 145 and r < 105)
    return cyan >= CYAN_LEVELUP_MAX


def _detect_toast_star(frame, left_x: int, y_est: int) -> int:
    """通过播报卡片星级槽的金色像素数区分 3★（金星）与 2★（银星）。"""
    box = (
        max(0, left_x + STAR_DX0),
        max(0, y_est + STAR_DY0),
        min(REF_W, left_x + STAR_DX1),
        min(REF_H, y_est + STAR_DY1),
    )
    crop = frame.crop(box)
    data = list(crop.get_flattened_data()) if hasattr(crop, "get_flattened_data") else list(crop.getdata())
    gold = sum(1 for r, g, b in data if r > 185 and g > 140 and b < 105 and r - b > 75)
    return 3 if gold >= GOLD_STAR3_MIN else 2


def _match_unit(vec: tuple[float, ...], templates: ToastTemplates) -> tuple[str, float, float]:
    best_id, best_sc, second_sc = "", -1.0, -1.0
    for uid, tv in templates.units:
        sc = _dot(vec, tv)
        if sc > best_sc:
            second_sc = best_sc
            best_sc = sc
            best_id = uid
        elif sc > second_sc:
            second_sc = sc
    return best_id, best_sc, best_sc - max(0.0, second_sc)


def _detect_self_row(frame) -> int:
    """按右侧大号白字血量条自动定位玩家自己当前排在第几行（0..7），默认 0。"""
    for idx in range(8):
        y0 = round(127 + idx * 53.5)
        crop = frame.crop((1182, max(0, y0), 1223, min(REF_H, y0 + 20)))
        marks = hud.read_marks(crop, 1.0)
        if re.fullmatch(r"[-?]*\d{1,3}[-?]*", "".join(m.char for m in marks)):
            return idx
    return 0


def detect_synthesis_toasts(
    image,
    templates: ToastTemplates,
    *,
    window: Rect | None = None,
) -> tuple[SynthesisToast, ...]:
    """从单帧云顶画面中提取全部 7 名对手的 2★/3★ 合成播报（动态跳过玩家本人所在行）。"""
    if not templates.units:
        return ()
    frame = normalize_frame(image, window)
    px = frame.load()
    self_row = _detect_self_row(frame)
    found: list[SynthesisToast] = []
    opp_idx = 0
    for idx, y_est in enumerate(ALL_ROW_YS):
        if idx == self_row:
            continue
        row_idx = opp_idx
        opp_idx += 1
        left_x = _find_toast_left(px, y_est)
        if left_x is None:
            continue
        ix0, iy0 = left_x + ICON_DX, y_est + ICON_DY
        if ix0 + ICON_SZ > REF_W or iy0 + ICON_SZ > REF_H:
            continue
        icon_crop = frame.crop((ix0, iy0, ix0 + ICON_SZ, iy0 + ICON_SZ))
        if _is_level_up_icon(icon_crop):
            continue
        uid, score, gap = _match_unit(_rgb_vec(icon_crop, size=18, trim=0.05), templates)
        if not uid or score < MATCH_MIN_SCORE or gap < MATCH_MIN_GAP:
            continue
        star = _detect_toast_star(frame, left_x, y_est)
        av_box = (AVATAR_X0, y_est + AVATAR_DY, min(REF_W, AVATAR_X0 + AVATAR_SZ), min(REF_H, y_est + AVATAR_DY + AVATAR_SZ))
        player_vec = _rgb_vec(frame.crop(av_box), size=12, trim=0.08)
        found.append(SynthesisToast(row_idx=row_idx, unit_id=uid, star=star, score=score, player_vec=player_vec))
    return tuple(found)
