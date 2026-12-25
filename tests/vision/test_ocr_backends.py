"""OCR 后端测试：Windows OCR 只在 Windows 上跑；RapidOCR 装了才跑。"""

import sys

import pytest

PIL = pytest.importorskip("PIL")


def _render(text: str, cjk: bool = False):
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (900, 200), (20, 24, 30))
    d = ImageDraw.Draw(img)
    font = None
    candidates = (
        ["C:/Windows/Fonts/msyh.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"]
        if cjk
        else ["C:/Windows/Fonts/arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    )
    for path in candidates:
        try:
            font = ImageFont.truetype(path, 48)
            break
        except OSError:
            continue
    if font is None:
        pytest.skip("没有可用字体")
    d.text((60, 70), text, font=font, fill=(240, 230, 200))
    return img


@pytest.mark.skipif(sys.platform != "win32", reason="Windows OCR 只在 Windows 上可用")
def test_windows_ocr_english():
    from grandmaster.vision.ocr import OcrUnavailable, WindowsOcrBackend

    try:
        backend = WindowsOcrBackend("en-US")
    except OcrUnavailable as exc:
        pytest.skip(str(exc))
    lines = backend.recognize(_render("Hello Mayhem"))
    text = " ".join(ln.text for ln in lines).lower()
    assert "hello" in text
    assert lines[0].box.w > 50


@pytest.mark.skipif(sys.platform != "win32", reason="Windows OCR 只在 Windows 上可用")
def test_windows_ocr_chinese_if_available():
    from grandmaster.vision.ocr import OcrUnavailable, WindowsOcrBackend

    try:
        backend = WindowsOcrBackend("zh-Hans-CN")
    except OcrUnavailable as exc:
        pytest.skip(str(exc))
    if not backend.language.lower().startswith("zh"):
        pytest.skip("系统没有中文 OCR")
    from grandmaster.vision.matcher import AugmentMatcher

    lines = backend.recognize(_render("泰坦的坚决", cjk=True))
    m = AugmentMatcher({1: "泰坦的坚决"})
    assert any(m.match_text(ln.text) for ln in lines)


def test_rapidocr_chinese():
    pytest.importorskip("rapidocr_onnxruntime")
    from grandmaster.vision.matcher import AugmentMatcher
    from grandmaster.vision.ocr import RapidOcrBackend

    lines = RapidOcrBackend().recognize(_render("鼓声暴起 低音轰鸣", cjk=True))
    m = AugmentMatcher({7: "鼓声暴起 低音轰鸣"})
    assert any(m.match_text(ln.text) == (7, 100.0) for ln in lines)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows OCR 只在 Windows 上可用")
def test_windows_ocr_splits_far_apart_words_on_one_line():
    """三张卡的名字在同一高度：Windows OCR 会合成一行，拆开后应该是三段。"""
    from PIL import Image, ImageDraw, ImageFont

    from grandmaster.vision.ocr import OcrUnavailable, WindowsOcrBackend

    try:
        backend = WindowsOcrBackend("en-US")
    except OcrUnavailable as exc:
        pytest.skip(str(exc))
    img = Image.new("RGB", (1600, 200), (20, 24, 30))
    font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 36)
    d = ImageDraw.Draw(img)
    for x, text in ((80, "Hello Mayhem"), (640, "Second Card"), (1200, "Third Option")):
        d.text((x, 80), text, font=font, fill=(240, 230, 200))
    texts = [ln.text.lower() for ln in backend.recognize(img)]
    assert len(texts) == 3, texts
    assert "hello" in texts[0] and "second" in texts[1] and "third" in texts[2]
