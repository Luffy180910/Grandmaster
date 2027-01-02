"""云顶右侧伤害统计面板离线读屏：在 2D 头像识别基础上补齐伤害条相对占比与物理/魔法/真伤色彩拆分。

仅依赖 Pillow 与已有 2D 弈子头像模板，零 Qt、零内存读取。
"""

from __future__ import annotations

from dataclasses import dataclass

REF_W, REF_H = 1280, 720
DMG_X, DMG_Y0, DMG_STEP, DMG_SZ = 1170, 224.0, 32.6, 22
BAR_X0, BAR_X1 = 1196, 1268  # 720p 下头像右侧水平伤害条区间


@dataclass(frozen=True)
class DamageEntry:
    """右侧伤害面板里的一行统计：弈子、星级、相对伤害占比与三类伤害色彩构成。"""

    unit_id: str
    star: int
    score: float
    share: float  # 0..1，相对面板第 1 名满条宽度的比例
    phys_pct: float  # 物理伤害（橙红）占比
    magic_pct: float  # 魔法伤害（蓝青）占比
    true_pct: float  # 真实伤害（亮白）占比

    def to_dict(self) -> dict[str, object]:
        return {
            "unit_id": self.unit_id,
            "star": self.star,
            "share": round(self.share, 3),
            "phys_pct": round(self.phys_pct, 3),
            "magic_pct": round(self.magic_pct, 3),
            "true_pct": round(self.true_pct, 3),
        }


def is_damage_panel_open(frame) -> bool:
    """检查右侧伤害面板是否真正展开：主体深青底板 + 最右侧留白纯深青（排除玩家圆头像榜单）+ 无弈子详情绿血条。"""
    px = frame.load()
    panel_dark = sum(
        1 for y in range(215, 360, 12) for x in range(1195, 1265, 10) if max(px[x, y]) < 65
    )
    if panel_dark < 45:
        return False
    # 真伤害面板最右边距（x=1264..1276）为均匀深青底色；常规玩家榜单此处是亮色小小英雄圆形头像与等级徽章
    edge_total = edge_dark = 0
    for y in range(185, 400, 10):
        for x in range(1264, 1277, 4):
            edge_total += 1
            r, g, b = px[x, y]
            if max(r, g, b) < 58 and r <= g + 12:
                edge_dark += 1
    if edge_dark / max(1, edge_total) < 0.85:
        return False
    # 排除右侧点开的弈子详情卡（y=240..270 横贯亮绿血条）
    hp_green = sum(
        1 for y in range(240, 270, 3) for x in range(1160, 1270, 6)
        if px[x, y][1] > 140 and px[x, y][1] - px[x, y][0] > 45 and px[x, y][1] - px[x, y][2] > 40
    )
    return hp_green < 18


def measure_damage_bar(frame, y_top: int) -> tuple[float, float, float, float]:
    """测算某一行伤害条的填充宽度占比（0..1）以及物理（橙）/魔法（蓝）/真伤（白）像素比例。"""
    px = frame.load()
    y0 = max(0, y_top + 12)
    y1 = min(REF_H, y_top + 20)
    if y1 <= y0:
        return 0.0, 0.0, 0.0, 0.0

    filled = phys = magic = true_d = 0
    width = max(1, BAR_X1 - BAR_X0)
    for x in range(BAR_X0, BAR_X1):
        col_p = col_m = col_t = 0
        for y in range(y0, y1):
            r, g, b = px[x, y]
            if r >= 150 and r - b >= 65 and g <= 165:
                col_p += 1
            elif b >= 145 and b - r >= 45:
                col_m += 1
            elif min(r, g, b) >= 185 and max(r, g, b) - min(r, g, b) <= 35:
                col_t += 1
        if col_p + col_m + col_t >= max(2, (y1 - y0) // 3):
            filled += 1
            if col_p >= col_m and col_p >= col_t:
                phys += 1
            elif col_m >= col_t:
                magic += 1
            else:
                true_d += 1
    if filled == 0:
        return 0.0, 0.0, 0.0, 0.0
    return filled / width, phys / filled, magic / filled, true_d / filled


def read_damage_entries(frame, panel_units) -> tuple[DamageEntry, ...]:
    """把 ``board._read_damage_panel`` 认出的头像行补上每行伤害条比例与伤害类型拆分。"""
    if not panel_units:
        return ()
    raw: list[tuple[object, float, float, float, float]] = []
    max_fill = 0.0
    for idx, pu in enumerate(panel_units):
        y_est = round(DMG_Y0 + idx * DMG_STEP)
        fill, p_pct, m_pct, t_pct = measure_damage_bar(frame, y_est)
        max_fill = max(max_fill, fill)
        raw.append((pu, fill, p_pct, m_pct, t_pct))
    denom = max_fill if max_fill > 0.05 else 1.0
    return tuple(
        DamageEntry(
            unit_id=pu.unit_id,
            star=pu.star,
            score=pu.score,
            share=min(1.0, fill / denom) if fill > 0.0 else 0.0,
            phys_pct=p_pct,
            magic_pct=m_pct,
            true_pct=t_pct,
        )
        for pu, fill, p_pct, m_pct, t_pct in raw
    )
