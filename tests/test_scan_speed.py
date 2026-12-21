"""三选一识别的节奏和速度：按是否阵亡决定连续识别、只看卡名那一条、按字间距拆行、保存排查截图。"""

import pytest

from hexaram.vision.capture import Rect
from hexaram.vision.matcher import AugmentMatcher, Box, OcrLine, split_words
from hexaram.vision.scanner import AugmentScanner, strip_region, upscale_for

NAMES = {101: "装甲冲击", 102: "高压锅", 103: "尖端发明家"}


def test_split_words_separates_cards_on_one_line():
    # Windows OCR 把三张卡的名字识别成一行；中文每个字是一个「词」，字之间有小间隙
    words = []
    for x0, name in ((300, "装甲冲击"), (820, "高压锅"), (1340, "尖端发明家")):
        for i, ch in enumerate(name):
            words.append((ch, Box(x0 + i * 26, 400, 24, 26)))
    lines = split_words(words)
    assert [ln.text.replace(" ", "") for ln in lines] == ["装甲冲击", "高压锅", "尖端发明家"]
    m = AugmentMatcher(NAMES)
    assert [c.augment_id for c in m.detect(lines)] == [101, 102, 103]
    # 一个名字里的字不会被拆开
    assert len(split_words([("回", Box(0, 0, 24, 26)), ("归", Box(30, 0, 24, 26))])) == 1
    assert split_words([]) == []


def test_upscale_by_window_height():
    assert upscale_for(1080) == 1.0 and upscale_for(1440) == 1.0
    assert upscale_for(720) == pytest.approx(1.5)
    assert upscale_for(900) == pytest.approx(1.2)
    assert upscale_for(400) == 2.0


def test_strip_region_covers_names_and_stays_in_window():
    win = Rect(0, 0, 1920, 1080)
    boxes = [Box(400, 420, 120, 26), Box(900, 420, 90, 26), Box(1400, 422, 150, 26)]
    r = strip_region(win, boxes)
    assert r.top < 420 and r.bottom > 448 and r.height < 120  # 只有一窄条
    assert r.left < 400 and r.right > 1550
    assert strip_region(win, [Box(-50, 1070, 120, 26)]).bottom <= 1080
    assert strip_region(win, []) is None


class FakeBackend:
    name = "fake"

    def __init__(self):
        self.sizes = []

    def recognize(self, image):
        self.sizes.append(image.size)
        w = image.width
        # 在图里按比例放三张卡的名字（坐标是图内坐标）
        return [OcrLine(n, Box(w * f, image.height * 0.4, w * 0.08, image.height * 0.05))
                for f, n in ((0.2, "装甲冲击"), (0.45, "高压锅"), (0.7, "尖端发明家"))]


def make_scanner(window: Rect):
    from PIL import Image

    grabbed = []

    def grabber(rect):
        grabbed.append(rect)
        return Image.new("RGB", (rect.width, rect.height))

    backend = FakeBackend()
    sc = AugmentScanner(backend, AugmentMatcher(NAMES), window_finder=lambda: window, grabber=grabber)
    return sc, backend, grabbed


def test_full_scan_at_1080p_is_not_upscaled_and_strip_scan_is_small():
    sc, backend, grabbed = make_scanner(Rect(0, 0, 1920, 1080))
    full = sc.scan()
    assert [c.augment_id for c in full.cards] == [101, 102, 103] and not full.strip
    assert backend.sizes[-1] == (grabbed[-1].width, grabbed[-1].height)  # 1080p 不放大
    strip = sc.scan(strip_boxes=[c.box for c in full.cards])
    assert strip.strip and grabbed[-1].height < grabbed[0].height / 3
    assert strip.image is not None


def test_small_window_is_upscaled():
    sc, backend, grabbed = make_scanner(Rect(0, 0, 1280, 720))
    sc.scan()
    assert backend.sizes[-1][1] == pytest.approx(grabbed[-1].height * 1.5, abs=1)


# ------------------------------------------------------------------ 控制器的识别节奏
@pytest.fixture()
def controller(tmp_path):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from hexaram.config import Settings
    from hexaram.ui.controller import Controller

    s = Settings(data_dir=str(tmp_path / "d"), auto_update_data=False, auto_update_app=False,
                 ocr_backend="none", scan_debug=False)
    s.save = lambda *a, **k: None
    c = Controller(s)
    class Dummy:
        matcher = None

    c.scanner = Dummy()  # 只要不是 None
    yield c
    c.shutdown()


def live(dead=False, t=600.0, mode="KIWI"):
    from hexaram.live import LiveState

    return LiveState(mode, t, "盖伦", "", 9, (), dead)


def snap(live_state, phase="InProgress"):
    from hexaram.ui.controller import ClientSnapshot

    return ClientSnapshot(lcu_connected=True, phase=phase, queue_id=2400, live=live_state)


def test_scan_mode_follows_death_and_start(controller):
    c = controller
    c.snapshot = snap(live(dead=False, t=600))
    assert c.scan_mode() == "idle"
    c.snapshot = snap(live(dead=True, t=600))
    assert c.scan_mode() == "fast"  # 阵亡时才能选海克斯
    c.snapshot = snap(live(dead=False, t=30))
    assert c.scan_mode() == "fast"  # 开局第一次
    c.snapshot = snap(None)
    assert c.scan_mode() == "normal"  # 拿不到游戏内数据
    c.snapshot = snap(live(mode="ARAM"), phase="InProgress")
    c.snapshot.queue_id = 450
    assert c.scan_mode() == "off"
    c.snapshot = snap(live(), phase="Lobby")
    assert c.scan_mode() == "off"


def _cards(xs=(400, 900, 1400), ids=(101, 102, 103)):
    from hexaram.vision.matcher import DetectedCard

    return [DetectedCard(a, NAMES[a], 100, Box(x, 420, 120, 26), NAMES[a]) for a, x in zip(ids, xs)]


def _result(cards, strip=False):
    from hexaram.vision.scanner import ScanResult

    return ScanResult(tuple(cards), Rect(0, 0, 1920, 1080), Rect(0, 0, 10, 10), (), 120.0, None, strip)


def test_strip_rescan_keeps_selection_until_full_scan_confirms(controller, mini_dir):
    c = controller
    c._load_dataset(mini_dir)
    c.champion_id = 1
    c.snapshot = snap(live(dead=True))
    ids = (101, 102, 103)
    c._on_scan(_result(_cards(ids=ids)), manual=False)
    assert c.current_selection is not None and len(c.current_selection.cards) == 3

    # 重随动画中，卡名那一条只读到两张：保留当前提示，下一次做完整识别
    c._on_scan(_result(_cards(ids=ids)[:2], strip=True), manual=False)
    assert len(c.current_selection.cards) == 3 and c._force_full

    # 选完关掉：完整识别两次都没有卡才清掉
    c._on_scan(_result([]), manual=False)
    assert c.current_selection is not None
    c._on_scan(_result([]), manual=False)
    assert c.current_selection is None


def test_scan_now_uses_strip_while_cards_are_shown(controller, mini_dir, monkeypatch):
    c = controller
    c._load_dataset(mini_dir)
    c.champion_id = 1
    c.snapshot = snap(live(dead=True))
    c._on_scan(_result(_cards()), manual=False)
    calls = []

    class Sc:
        def scan(self, require_window=True, strip_boxes=None):
            calls.append(strip_boxes)
            return None

    c.scanner = Sc()
    monkeypatch.setattr(c.executor, "submit", lambda fn, *a: fn(*a))
    for _ in range(8):
        c.scan_now(manual=False)
    assert calls[0] is not None and len(calls[0]) == 3
    assert any(b is None for b in calls)  # 隔几次做一次完整识别
    c.scan_now(manual=True)
    assert calls[-1] is None  # 手动识别总是完整识别


def test_save_scan_debug_writes_and_prunes(tmp_path):
    from PIL import Image

    from hexaram.vision.debug import save_scan_debug
    from hexaram.vision.scanner import ScanResult

    res = ScanResult(tuple(_cards()[:1]), Rect(0, 0, 1920, 1080), Rect(150, 130, 1613, 648),
                     (OcrLine("装甲冲击", Box(400, 420, 120, 26)), OcrLine("高 压锅?", Box(900, 420, 90, 26))),
                     310.0, Image.new("RGB", (64, 32)), False)
    for i in range(5):
        path = save_scan_debug(tmp_path, res, f"partial1-{i}", keep=3)
    assert path.exists()
    assert len(list(tmp_path.glob("*.jpg"))) == 3 and len(list(tmp_path.glob("*.txt"))) == 3
    txt = path.with_suffix(".txt").read_text(encoding="utf-8")
    assert "1920x1080" in txt and "高 压锅?" in txt and "310 ms" in txt


def test_champion_from_live_title(mini_dir):
    from hexaram.data import Dataset

    ds = Dataset.load(mini_dir)
    champ = ds.champions[1]
    assert ds.champion_by_live_name(champ.title).id == 1
    assert ds.champion_by_live_name(champ.name).id == 1
    assert ds.champion_by_live_name("不存在") is None and ds.champion_by_live_name("") is None
