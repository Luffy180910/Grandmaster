"""卡名的图像处理、指纹和读字。"""

import json
from pathlib import Path

from PIL import Image, ImageDraw

from grandmaster.geometry import Box
from grandmaster.vision import ink
from grandmaster.vision.matcher import AugmentMatcher, OcrLine, normalize
from grandmaster.vision.reader import NameReader


def bars(offsets, background=(1, 15, 16)):
    """几道细竖线当作笔画。"""
    img = Image.new("RGB", (260, 32), background)
    d = ImageDraw.Draw(img)
    for x in offsets:
        d.rectangle((x, 6, x + 2, 25), fill=(240, 236, 222))
    return img


def test_strokes_survive_gold_glow():
    """重随的金色特效会被去掉，白字留下。"""
    img = bars([120, 128, 136])
    glow = Image.blend(img, Image.new("RGB", img.size, (230, 160, 40)), 0.5)
    s = ink.strokes(glow)
    assert s.getpixel((121, 15)) > 60 and s.getpixel((60, 15)) == 0


def test_signature_ignores_glow_but_sees_changes():
    a = ink.signature(bars([100, 110, 120, 130]))
    hover = ink.signature(Image.blend(bars([100, 110, 120, 130]), Image.new("RGB", (260, 32), (120, 130, 150)), 0.12))
    assert not ink.changed(a, a) and not ink.changed(a, hover)
    assert ink.changed(a, ink.signature(bars([100, 110, 120, 145])))
    assert ink.changed(a, b"")


def test_repeated_text_is_folded():
    m = AugmentMatcher({1: "大力", 2: "罪恶快感", 3: "罪恶快感！", 4: "水果化"})
    assert m.exact("大力大力", True) == 1 and m.exact("大力大力") is None
    assert m.exact("罪恶快感！罪恶快感！", True) == 3 and m.exact("罪恶快感罪恶快感", True) == 2


def test_real_windows_readings():
    """Windows 自带识别读出来的真实结果（现画的卡名，挑了难读的）：能认的都认对，拿不准的不认。"""
    data = json.loads((Path(__file__).parent / "windows_readings.json").read_text(encoding="utf-8"))
    names = {int(k): v for k, v in data["names"].items()}
    matcher = AugmentMatcher(names)

    class Replay:
        name = "回放"

        def recognize(self, image):
            text = self.texts.pop(0)
            return [OcrLine(text, Box(0, 0, 1, 1))] if text else []

    replay = Replay()
    reader = NameReader(replay, matcher)
    wrong, unread = [], 0
    for case in data["cases"]:
        replay.texts = list(case["texts"])
        got = reader.read(Image.new("RGB", (260, 32)), 1.0).augment_id
        if got is None:
            unread += 1
        elif normalize(names[got]) != normalize(case["name"]):
            wrong.append((case["name"], names[got]))
    assert not wrong
    assert unread <= 5 and len(data["cases"]) > 50
