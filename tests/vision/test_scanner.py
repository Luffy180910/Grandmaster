"""截图区域、放大、只看卡名那一条、按字间距拆行、保存排查截图。"""

import pytest

from hexaram.geometry import Box, Rect
from hexaram.vision.matcher import AugmentMatcher, DetectedCard, OcrLine, split_words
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


def test_save_scan_debug_writes_and_prunes(tmp_path):
    from PIL import Image

    from hexaram.vision.debug import save_scan_debug
    from hexaram.vision.scanner import ScanResult

    res = ScanResult((DetectedCard(101, "装甲冲击", 100, Box(400, 420, 120, 26), "装甲冲击"),), Rect(0, 0, 1920, 1080), Rect(150, 130, 1613, 648),
                     (OcrLine("装甲冲击", Box(400, 420, 120, 26)), OcrLine("高 压锅?", Box(900, 420, 90, 26))),
                     310.0, Image.new("RGB", (64, 32)), False)
    for i in range(5):
        path = save_scan_debug(tmp_path, res, f"partial1-{i}", keep=3)
    assert path.exists()
    assert len(list(tmp_path.glob("*.jpg"))) == 3 and len(list(tmp_path.glob("*.txt"))) == 3
    txt = path.with_suffix(".txt").read_text(encoding="utf-8")
    assert "1920x1080" in txt and "高 压锅?" in txt and "310 ms" in txt
