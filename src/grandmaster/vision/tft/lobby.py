"""云顶右侧 8 名玩家实时人口等级与连胜/连败读屏：纯 Pillow + hud 字形模板，零 OCR、零内存读取。

坐标照国服 S19 1920×1080 真机对局实测标定：
- 右侧 8 家玩家头像右下角圆形等级徽章（1080p 基准 ``x=1894..1914``）：
  本人所在行因头像框更大，本人行数字顶边下移 10px（高度 10px），本人以下各行统一下移 11px（高度 8px）；
- 商店顶部金币右侧为连胜（暖橙火焰）/连败（冷蓝火焰）标识与数字（1080p ``x=1030..1110, y=886..914``）。
"""

from __future__ import annotations

from dataclasses import dataclass

from grandmaster.vision.tft import hud

REF_W, REF_H = 1920.0, 1080.0
ROWS = 8
ROW_STEP_1080 = 80.0

LV_X0, LV_X1 = 1894.0, 1914.0
LV_Y0_NORMAL = 223.0
LV_Y0_SELF = 233.0
LV_Y0_BELOW = 234.0

STREAK_FLAME_BOX = (1030.0, 886.0, 1064.0, 916.0)
STREAK_NUM_BOX = (1064.0, 878.0, 1104.0, 912.0)  # 顶边留足 8px 避免切掉 2/3/8 顶弧，右边避开棋盘亮角


@dataclass(frozen=True)
class LobbyPlayer:
    """右侧榜单单行玩家的人口等级与是否本人标记（不存任何玩家昵称）。"""

    row: int  # 0..7，从上到下按血量排名
    level: int | None
    is_self: bool = False


@dataclass(frozen=True)
class LobbySnapshot:
    """单帧读出的全场 8 家实时人口等级与己方当前连胜/连败。"""

    self_row: int  # 0..7，未定位到时为 -1
    players: tuple[LobbyPlayer, ...]
    streak: int | None = None  # 连胜/连败场数
    streak_kind: str = ""  # "win" | "loss" | ""

    def level_at(self, row: int) -> int | None:
        for p in self.players:
            if p.row == row:
                return p.level
        return None

    def levels_list(self) -> list[int | None]:
        return [p.level for p in self.players]


def _read_small_digits(src_rgb, box_1080: tuple[float, float, float, float], *, digit_h_1080: float, max_val: int) -> int | None:
    sx, sy = src_rgb.width / REF_W, src_rgb.height / REF_H
    x0, y0 = max(0, round(box_1080[0] * sx)), max(0, round(box_1080[1] * sy))
    x1, y1 = min(src_rgb.width, round(box_1080[2] * sx)), min(src_rgb.height, round(box_1080[3] * sy))
    if x1 <= x0 + 2 or y1 <= y0 + 2:
        return None
    crop = src_rgb.crop((x0, y0, x1, y1))
    est_h = max(4.0, digit_h_1080 * sy)
    low = hud.whiteness(crop, 10.5 / est_h)
    if low is None:
        return None
    shapes = hud._shapes()
    out: list[str] = []
    for left, right in hud._runs(low):
        side = 1 if right - left > 4 else 0
        bb = low.crop((left + side, 0, right - side, low.height)).point(lambda v: 255 if v > hud.STROKE else 0).getbbox()
        if not bb or not (7 <= bb[3] - bb[1] <= hud.CELL_H):
            continue
        mine = hud.cell(low, left, bb[1], right, bb[3])
        ranked = sorted((hud._apart(mine, sh), k) for k, sh in enumerate(shapes))[:2]
        if ranked[0][0] <= 0.34 and ranked[1][0] - ranked[0][0] >= 0.02:
            out.append(str(ranked[0][1]))
    if not out:
        return None
    val = int("".join(out))
    return val if 1 <= val <= max_val else None


def find_self_row(src_rgb) -> int:
    """定位本人当前在右侧榜单中的行号（0..7）：只有本人大头像的亮金外环会探出到 1080p ``x=1830..1848``。"""
    sx, sy = src_rgb.width / REF_W, src_rgb.height / REF_H
    px = src_rgb.load()
    # 若右侧正打开弈子详情卡（y=360..392 整排横贯绿血条），跳过榜单识别
    step_x, step_y = max(2, round(6 * sx)), max(1, round(3 * sy))
    hp_green = sum(
        1
        for y in range(round(360 * sy), min(src_rgb.height, round(392 * sy)), step_y)
        for x in range(round(1685 * sx), min(src_rgb.width, round(1895 * sx)), step_x)
        if px[x, y][1] > 145 and px[x, y][1] - px[x, y][0] > 45 and px[x, y][1] - px[x, y][2] > 40
    )
    if hp_green >= 80:
        return -1

    best_row, best_gold = -1, 0
    step = max(1, round(sx))
    x0, x1 = max(0, round(1830 * sx)), min(src_rgb.width, round(1848 * sx))
    for row in range(ROWS):
        y_top = 176.0 + row * 80.2
        y0, y1 = max(0, round((y_top + 4) * sy)), min(src_rgb.height, round((y_top + 74) * sy))
        if x1 <= x0 + 2 or y1 <= y0 + 4:
            continue
        gold = 0
        for y in range(y0, y1, step):
            for x in range(x0, x1, step):
                r, g, b = px[x, y]
                if r > 185 and g > 145 and b < 105 and r - b > 90:
                    gold += 1
        if gold > best_gold:
            best_gold, best_row = gold, row
    return best_row if best_gold >= 50 else -1


def read_streak(src_rgb) -> tuple[int | None, str]:
    """读取商店顶部的连胜/连败次数与类型（暖橙火焰 = win，冷蓝火焰 = loss）。"""
    sx, sy = src_rgb.width / REF_W, src_rgb.height / REF_H
    px = src_rgb.load()
    fx0, fy0 = max(0, round(STREAK_FLAME_BOX[0] * sx)), max(0, round(STREAK_FLAME_BOX[1] * sy))
    fx1, fy1 = min(src_rgb.width, round(STREAK_FLAME_BOX[2] * sx)), min(src_rgb.height, round(STREAK_FLAME_BOX[3] * sy))
    warm = cool = 0
    step = max(1, round(sx))
    for y in range(fy0, fy1, step):
        for x in range(fx0, fx1, step):
            r, g, b = px[x, y]
            if r > 165 and r - b > 65:
                warm += 1
            elif b > 150 and b - r > 40:
                cool += 1
    if max(warm, cool) < 18:
        return None, ""
    kind = "win" if warm >= cool else "loss"
    val = _read_small_digits(src_rgb, STREAK_NUM_BOX, digit_h_1080=15.5, max_val=20)
    return val, (kind if val is not None else "")


def read_lobby_snapshot(frame, *, native=None) -> LobbySnapshot:
    """读取当前帧右侧 8 名玩家实时人口等级与己方连胜/连败（不依赖 OCR）。"""
    src = native if native is not None and native.size != (1280, 720) else frame
    self_row = find_self_row(src)
    players: list[LobbyPlayer] = []
    for row in range(ROWS):
        if self_row >= 0 and row == self_row:
            y_top, dh = LV_Y0_SELF + row * ROW_STEP_1080, 10.0
        elif self_row >= 0 and row > self_row:
            y_top, dh = LV_Y0_BELOW + row * ROW_STEP_1080, 8.0
        else:
            y_top, dh = LV_Y0_NORMAL + row * ROW_STEP_1080, 8.0
        lv = _read_small_digits(src, (LV_X0, y_top - 2.5, LV_X1, y_top + dh + 2.5), digit_h_1080=dh, max_val=11)
        players.append(LobbyPlayer(row=row, level=lv, is_self=(row == self_row)))
    streak, kind = read_streak(src)
    return LobbySnapshot(self_row=self_row, players=tuple(players), streak=streak, streak_kind=kind)
