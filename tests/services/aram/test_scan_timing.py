"""识别的时机和显示：假时钟 + 现画的选卡界面，跑真正的控制器和识别流程。"""

from dataclasses import replace

import pytest

pytest.importorskip("PySide6")

from grandmaster.services.aram import scan_policy as policy  # noqa: E402
from grandmaster.services.aram.card_tracker import CardTracker, Gone, Show, Waiting  # noqa: E402
from grandmaster.vision.aram.scanner import Slot  # noqa: E402
from grandmaster.vision.matcher import AugmentMatcher, DetectedCard  # noqa: E402
from tests.vision.screens import Screen, make_scanner  # noqa: E402

FLIP_S = 0.6  # 重随翻牌动画大约多久


class Game:
    """假时钟下的一局游戏。"""

    def __init__(self, controller, monkeypatch, tmp_path):
        self.c, self.now = controller, 1000.0
        self.screen = Screen([])
        self.log: list[tuple[float, object]] = []
        monkeypatch.setattr("grandmaster.services.aram.scan_service.time.time", lambda: self.now)
        monkeypatch.setattr(controller.workers.ocr, "submit", lambda fn, *a: fn(*a))
        monkeypatch.setattr(controller.scan, "debug_dir", lambda: tmp_path / "shots")
        self.use(AugmentMatcher(controller.dataset.augment_names()))

    def use(self, matcher, wrong=None):
        self.c.scan.scanner, self.ocr = make_scanner(self.screen, matcher, wrong)

    def play(self, seconds, until=None):
        """时间一格一格往前走；until 成立时返回过了几秒。"""
        start = self.now
        while self.now - start < seconds:
            self.now += policy.TICK_MS / 1000
            self.c.scan.tick()
            if until is not None and until():
                return round(self.now - start, 3)
        return None

    def shown(self):
        return [card.name for card in self.c.selection.cards] if self.c.selection else []


@pytest.fixture()
def game(tmp_path, mini_dir, monkeypatch):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from grandmaster.config import Settings
    from grandmaster.services.controller import Controller

    s = Settings(data_dir=str(tmp_path / "d"), auto_update_data=False, auto_update_app=False, ocr_backend="none")
    s.save = lambda *a, **k: None
    c = Controller(s)
    c.data.load(mini_dir)
    c.champion_id = 1
    c.game.snapshot = snap(live(dead=True))
    yield Game(c, monkeypatch, tmp_path)
    c.shutdown()


def live(dead=False, t=600.0, mode="KIWI"):
    from grandmaster.game.live import LiveState

    return LiveState(mode, t, "盖伦", "", 9, (), dead)


def snap(live_state, phase="InProgress", queue=2400):
    from grandmaster.services.models import ClientSnapshot

    return ClientSnapshot(lcu_connected=True, phase=phase, queue_id=queue, live=live_state)


# ------------------------------------------------------------------ 多快能看到
@pytest.mark.parametrize("dead,limit", [(True, 0.15), (False, 0.35)])
def test_cards_are_shown_quickly_dead_or_alive(game, dead, limit):
    game.c.game.snapshot = snap(live(dead=dead))
    game.play(2)
    game.screen.names = ["金色甲", "金色乙", "金色丙"]
    assert game.play(3, lambda: len(game.shown()) == 3) <= limit


@pytest.mark.parametrize("position", [0, 1, 2])
def test_reroll_updates_every_position_and_never_advises_on_two(game, position):
    game.screen.names = ["金色甲", "金色乙", "金色丙"]
    game.play(1)
    seen = []
    game.c.selectionChanged.connect(lambda v: seen.append(len(v.cards) if v else 0))
    waiting = []
    game.c.selectionWaiting.connect(lambda valid: waiting.append(len(valid)))
    game.screen.names[position] = None
    game.play(FLIP_S)
    assert waiting == [2]
    game.screen.names[position] = "金色戊"
    assert game.play(3, lambda: "金色戊" in game.shown()) <= 0.15
    assert seen == [3]  # 从没拿两张卡给过推荐


def test_two_rerolls_in_a_row(game):
    game.screen.names = ["金色甲", "金色乙", "金色丙"]
    game.play(1)
    game.screen.names[0] = None
    game.play(0.3)
    game.screen.names[2] = None
    game.play(0.3)
    game.screen.names[0] = "金色戊"
    game.play(0.3)
    assert game.shown() == ["金色甲", "金色乙", "金色丙"]  # 还在等另一张
    game.screen.names[2] = "命运之武器"
    game.play(0.3)
    assert game.shown() == ["金色戊", "金色乙", "命运之武器"]


def test_mixed_rarity_reroll(game):
    """银色重随出金色：照样认，重随收益改按三种稀有度估，并且记到这一局结束。"""
    game.screen.names = ["金色甲", "金色乙", "金色丙"]
    game.play(1)
    assert not game.c.selection.advice.mixed
    game.screen.names = ["金色甲", "白银之刃", "金色丙"]
    game.play(1)
    assert game.shown() == ["金色甲", "白银之刃", "金色丙"] and game.c.selection.advice.mixed
    game.screen.names = ["金色甲", "金色乙", "金色戊"]
    game.play(1)
    assert game.c.selection.advice.mixed


def test_round_is_counted_and_narrows_the_pool(game):
    """第几次选海克斯跟着局势走，重随卡池去掉这一轮不出的和已经出现过的。"""
    def level(n):
        game.c.game.snapshot = snap(replace(live(dead=True), level=n))

    level(3)
    game.screen.names = ["金色甲", "金色乙", "金色丙"]
    game.play(1)
    first = game.c.selection.advice
    assert first.round_no == 1
    game.screen.names[0] = "金色戊"  # 重随：还是第 1 次，金色甲不会再出
    game.play(1)
    again = game.c.selection.advice
    assert again.round_no == 1 and again.pool_size == first.pool_size - 1
    game.screen.names = []
    game.play(1)
    level(7)
    game.screen.names = ["命运之武器", "白银之刃"] + ["升级：中娅"]
    game.play(1)
    assert game.c.selection.advice.round_no == 2
    game.c._new_game()
    game.c.set_champion(1)
    level(3)
    game.screen.names = ["金色甲", "金色乙", "金色丙"]
    game.play(1)
    assert game.c.selection.advice.round_no == 1 and game.c.selection.advice.pool_size == first.pool_size


def test_new_game_without_the_client(game):
    """没连上客户端：游戏时间倒退说明换了一局，轮次从头数。"""
    game.c._rounds.see([1, 2, 3], 12)
    before = snap(live(dead=True, t=900), phase=None)
    game.c._on_client(before, before)
    assert game.c._rounds.current == 3
    game.c._on_client(snap(live(dead=False, t=5), phase=None), before)
    assert game.c._rounds.current is None


def test_four_cards(game):
    game.screen.names = ["金色甲", "金色乙", "金色丙", "金色戊"]
    game.play(1)
    assert game.shown() == game.screen.names
    assert list((game.c.scan.debug_dir()).glob("*-four.jpg"))  # 第一次见到四选一，存一张用来核对位置


# ------------------------------------------------------------------ 什么时候收起来
def test_closing_the_screen_clears_quickly(game):
    game.screen.names = ["金色甲", "金色乙", "金色丙"]
    game.play(1)
    game.screen.names = []
    assert game.play(3, lambda: not game.shown()) <= 0.5


def test_scoreboard_does_not_duplicate_history(game):
    from grandmaster.geometry import Rect

    game.screen.names = ["金色甲", "金色乙", "金色丙"]
    game.play(1)
    game.screen.cover = Rect(200, 100, 1700, 900)
    game.play(1)
    assert game.shown() == []
    game.screen.cover = None
    game.play(1)
    assert len(game.shown()) == 3 and len(game.c.history) == 1


def test_unreadable_card_is_reported_and_saved(game):
    game.use(game.c.scan.scanner.reader.matcher, wrong={"金色乙": ""})
    game.screen.names = ["金色甲", "金色乙", "金色丙"]
    assert game.play(3, lambda: len(game.shown()) == 2) >= 0.8
    assert game.c.selection.missing == 1
    game.play(5)
    assert len(list(game.c.scan.debug_dir().glob("*-unread.jpg"))) == 1


def test_missing_champion_is_not_overwritten(game):
    messages = []
    game.c.statusChanged.connect(lambda kind, text: messages.append(text) if kind == "scan" else None)
    game.c.champion_id = None
    game.screen.names = ["金色甲", "金色乙", "金色丙"]
    game.play(1)
    assert "英雄" in messages[-1] and game.shown() == []
    game.c.set_champion(1)  # 卡没变，但现在知道英雄了
    assert game.shown() == ["金色甲", "金色乙", "金色丙"]


def test_new_data_or_owned_augments_refresh_the_advice(game, mini_dir):
    game.screen.names = ["金色甲", "金色乙", "金色丙"]
    game.play(1)
    pool = game.c.selection.advice.pool_size
    game.c.mark_owned(3081)
    assert game.c.selection.advice.pool_size == pool - 1 and len(game.c.history) == 1
    before = game.c.selection
    game.c.data.load(mini_dir)
    assert game.c.selection is not before
    game.play(1)
    assert len(game.shown()) == 3


# ------------------------------------------------------------------ 手动识别
def test_manual_scan_keeps_looking_for_a_while(game):
    game.c.game.snapshot = snap(live(dead=False))
    game.c.scan.scan()
    assert game.c.scan.mode() == "close"
    game.now += policy.MANUAL_BOOST_S + 1
    assert game.c.scan.mode() == "watch"


# ------------------------------------------------------------------ 规则
def test_scan_mode(game):
    c = game.c
    for state, mode in [
        (snap(live(dead=False, t=600)), "watch"),
        (snap(live(dead=True, t=600)), "close"),  # 阵亡时才能选海克斯
        (snap(live(dead=False, t=30)), "close"),  # 开局第一次
        (snap(None), "close"),  # 拿不到游戏内数据
        (snap(live(mode="ARAM"), queue=450), "off"),
        (snap(live(), phase="Lobby"), "off"),
    ]:
        c.game.snapshot = state
        assert c.scan.mode() == mode


def test_slow_machines_get_a_rest():
    assert policy.is_due("close", 10.0, 9.9, 5) and not policy.is_due("close", 10.0, 9.95, 5)
    assert not policy.is_due("close", 10.0, 9.8, 200) and policy.is_due("close", 10.0, 9.6, 200)
    assert not policy.is_due("off", 10.0, 0.0, 0)
    assert policy.wants_deep("close", False, 10, 8) and not policy.wants_deep("close", True, 10, 8)
    assert not policy.wants_deep("watch", False, 10, 0)


def slot(aid=None, visible=True):
    return Slot(visible, DetectedCard(aid, str(aid), 100, None, "") if aid else None)


def test_tracker_rules():
    t = CardTracker()
    assert t.update((), 0) is None
    assert t.update((slot(1), slot(), slot(3)), 0) is None  # 刚出现，还在读
    assert [c.augment_id for c in t.update((slot(1), slot(2), slot(3)), 0.1).cards] == [1, 2, 3]
    assert t.update((slot(1), slot(2), slot(3)), 0.2) is None  # 没变化不重复通知
    assert t.update((slot(1), slot(visible=False), slot(3)), 0.3) == Waiting((1, 3))
    assert t.update((slot(1), slot(visible=False), slot(3)), 9) is None  # 看不到就一直等，不凑合
    assert t.update((slot(1), slot(), slot(3)), 9.1) is None
    event = t.update((slot(1), slot(), slot(3)), 10)
    assert isinstance(event, Show) and event.missing == 1
    assert t.update((), 10.1) is None and t.active
    assert t.update((), 10.5) == Gone() and not t.active
