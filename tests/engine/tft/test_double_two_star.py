"""追三双两星跟踪器与站位变动解析单元测试（纯 Python，无 Qt）。"""

from __future__ import annotations

from dataclasses import dataclass

from grandmaster.data.tft.model import Catalog, Unit, UnitStats
from grandmaster.engine.tft.battle_sim import SimBoard, SimUnit
from grandmaster.engine.tft.double_two_star import DoubleTwoStarTracker, detect_double_two_star_on_board
from grandmaster.engine.tft.pos_diff import ally_hex_720, compute_pos_moves, project_720_to_rect


@dataclass(frozen=True)
class _FakeToast:
    row_idx: int
    unit_id: str
    star: int
    player_vec: tuple[float, ...]


def _catalog() -> Catalog:
    st = UnitStats((800.0, 1440.0, 2592.0), (50.0, 75.0, 112.0), 40.0, 40.0, 0.75, 4, 0.0, 60.0)
    return Catalog(
        season="S19",
        patch="19.2",
        updated="2026-12-30",
        units={
            "ahri": Unit("ahri", "阿狸", 4, (), "法师", "欺诈宝珠", "", st, "https://example.com/ahri.png"),
            "garen": Unit("garen", "盖伦", 2, (), "坦克", "审判", "", st, "https://example.com/garen.png"),
        },
        traits={},
        items={},
        augments={},
    )


def test_tracker_clusters_across_rows_deduplicates_and_resets_on_three_star():
    cat = _catalog()
    tracker = DoubleTwoStarTracker(dedup_s=12.0)
    p1_vec = (0.8, 0.6, 0.0, 0.0)
    p1_shifted = (0.78, 0.625, 0.0, 0.0)  # 略有光照波动、且排位换到另一行
    p2_vec = (0.0, 0.0, 0.8, 0.6)

    # 第一次合出 2★ 阿狸：只记录 1 次，不提醒
    assert tracker.observe([_FakeToast(1, "ahri", 2, p1_vec)], cat, at=100.0, game_id=1.0) == ()
    # 4 秒后同一播报仍在屏幕上：去重不重复计数
    assert tracker.observe([_FakeToast(1, "ahri", 2, p1_vec)], cat, at=104.0, game_id=1.0) == ()
    # 另一名对手合出 2★ 阿狸：分开计数，不混淆
    assert tracker.observe([_FakeToast(4, "ahri", 2, p2_vec)], cat, at=110.0, game_id=1.0) == ()

    # 对手 1 排位变到第 3 行后合出第二个 2★ 阿狸：触发强提醒！
    alerts = tracker.observe([_FakeToast(3, "ahri", 2, p1_shifted)], cat, at=130.0, game_id=1.0)
    assert len(alerts) == 1
    assert alerts[0].unit_id == "ahri" and alerts[0].unit_name == "阿狸" and alerts[0].cost == 4 and alerts[0].count == 2

    # 135s 内同一播报不重复弹
    assert tracker.observe([_FakeToast(3, "ahri", 2, p1_shifted)], cat, at=135.0, game_id=1.0) == ()

    # 合出 3★ 后计数清零；随后再合 1 个 2★ 不会误报
    assert tracker.observe([_FakeToast(3, "ahri", 3, p1_shifted)], cat, at=150.0, game_id=1.0) == ()
    assert tracker.observe([_FakeToast(3, "ahri", 2, p1_shifted)], cat, at=170.0, game_id=1.0) == ()

    # 新开一局清空旧记录
    assert tracker.observe([_FakeToast(1, "ahri", 2, p1_vec)], cat, at=200.0, game_id=2.0) == ()


def test_detect_double_two_star_on_enemy_board():
    cat = _catalog()
    board = SimBoard(units=(
        SimUnit("ahri", star=2, row=3, col=0),
        SimUnit("ahri", star=2, row=3, col=6),
        SimUnit("garen", star=1, row=0, col=3),
        SimUnit("garen", star=2, row=0, col=4),
    ))
    alerts = detect_double_two_star_on_board(cat, board, at=50.0)
    assert len(alerts) == 1
    assert alerts[0].unit_id == "ahri" and alerts[0].count == 2 and alerts[0].source == "board"


def test_compute_pos_moves_and_perspective_projection():
    cat = _catalog()
    base = SimBoard(units=(
        SimUnit("garen", star=2, row=0, col=2),
        SimUnit("ahri", star=2, row=3, col=0, items=("rabadon",)),
    ))
    opt = SimBoard(units=(
        SimUnit("garen", star=2, row=0, col=2),  # 原地不动
        SimUnit("ahri", star=2, row=3, col=6, items=("rabadon",)),  # 换到右底角
    ))
    moves = compute_pos_moves(cat, base, opt)
    by_id = {m.unit_id: m for m in moves}
    assert not by_id["garen"].moved and (by_id["garen"].old_col, by_id["garen"].new_col) == (2, 2)
    assert by_id["ahri"].moved and (by_id["ahri"].old_col, by_id["ahri"].new_col) == (0, 6)

    # 720p 原点与 21:9 柱状缩放校验
    x720, y720 = ally_hex_720(3, 3)
    assert x720 == 644.0 and y720 == 454.0
    px, py = project_720_to_rect(x720, y720, 2560.0, 1080.0)
    # 1080p 高对应 16:9 宽 1920，两侧各黑边 320px
    assert abs(px - (320.0 + 644.0 * 1.5)) < 1.0 and abs(py - 454.0 * 1.5) < 1.0
