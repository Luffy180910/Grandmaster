"""现画的选海克斯界面，尺寸和颜色照真实截图量的，不含游戏画面。"""

from __future__ import annotations

from PIL import Image, ImageDraw

from grandmaster.geometry import Box, Rect
from grandmaster.vision.matcher import OcrLine

WINDOW = Rect(0, 0, 1920, 1080)
FRAME = {"silver": (139, 139, 139), "gold": (218, 192, 158), "prismatic": (170, 120, 210)}
FACE = (1, 15, 16)


class Screen:
    """一块假的屏幕：names 里每张卡写名字，None 表示这张卡正在翻（看不到卡框）。"""

    def __init__(self, names=(), window: Rect = WINDOW, scale: float | None = None, shift_y: int = 0, frame="silver") -> None:
        self.names = list(names)
        self.window = window
        self.s = scale if scale is not None else window.height / 1080
        self.shift_y = shift_y
        self.frame = frame
        self.cover: Rect | None = None  # 计分板之类挡住的地方
        self.chat = ""  # 聊天框里的字
        self.grabs: list[Rect] = []

    def centers(self) -> list[float]:
        n = len(self.names)
        return [self.window.width / 2 + (i - (n - 1) / 2) * 368 * self.s for i in range(n)]

    def render(self) -> Image.Image:
        w, h, s = self.window.width, self.window.height, self.s
        img = Image.new("RGB", (w, h), (40, 28, 52))
        d = ImageDraw.Draw(img)
        for name, cx in zip(self.names, self.centers()):
            top, bottom = 192 * h / 1080 + self.shift_y, 192 * h / 1080 + self.shift_y + 527 * s
            if name is None:
                d.rectangle((cx - 160 * s, top, cx + 160 * s, bottom), fill=(200, 140, 50))
                continue
            d.rectangle((cx - 160 * s, top, cx + 160 * s - 1, bottom), fill=FRAME[self.frame])
            d.rectangle((cx - 139 * s, top + 21 * s, cx + 139 * s, bottom - 21 * s), fill=FACE)
            y = top + 253 * s
            for k, ch in enumerate(name):  # 每个字画成不同的小方块图案，指纹能分得开
                x = cx + (k - len(name) / 2) * 20 * s
                code = ord(ch)
                for b in range(12):
                    if code >> b & 1:
                        d.rectangle((x + (b % 4) * 4.5 * s, y - 8 * s + (b // 4) * 6 * s, x + (b % 4) * 4.5 * s + 3 * s,
                                     y - 8 * s + (b // 4) * 6 * s + 4 * s), fill=(240, 236, 222))
        if self.cover is not None:
            c = self.cover
            d.rectangle((c.left, c.top, c.right, c.bottom), fill=(10, 30, 38))
        return img

    def grab(self, rect: Rect) -> Image.Image:
        self.grabs.append(rect)
        img = self.render().crop((rect.left - self.window.left, rect.top - self.window.top,
                                  rect.right - self.window.left, rect.bottom - self.window.top))
        img.info["at"] = rect
        return img


class ScreenOcr:
    """照着假屏幕念名字的 OCR。wrong 可以让某个名字读错；大图里照实读不到三个字以内的名字（和 Windows 一样）。"""

    name = "假的 OCR"

    def __init__(self, screen: Screen, wrong: dict[str, str] | None = None) -> None:
        self.screen = screen
        self.wrong = wrong or {}
        self.calls = 0
        self.next: str | None = None

    def recognize(self, image) -> list[OcrLine]:
        self.calls += 1
        if self.next is not None:  # 单独一张卡（由 watch_crops 告诉它是哪张）
            text = self.wrong.get(self.next, self.next)
            return [OcrLine(text, Box(0, 0, 10, 10))] if text else []
        rect, s = image.info.get("at"), self.screen.s
        lines = []
        if self.screen.chat:
            lines.append(OcrLine(self.screen.chat, Box(20, 500, 200, 18)))
        for name, cx in zip(self.screen.names, self.screen.centers()):
            if name and len(name) > 3 and rect is not None:
                y = 192 * self.screen.window.height / 1080 + self.screen.shift_y + 253 * s
                lines.append(OcrLine(name, Box(cx - len(name) * 10 * s - rect.left, y - 10 * s - rect.top, len(name) * 20 * s, 20 * s)))
        return lines


def make_scanner(screen: Screen, matcher, wrong: dict[str, str] | None = None):
    """真正的识别流程 + 假屏幕 + 假 OCR。读某张卡之前告诉假 OCR 这是哪张。"""
    from grandmaster.vision.aram.scanner import CardScanner

    ocr = ScreenOcr(screen, wrong)

    class Scanner(CardScanner):
        def _slot(self, i, visible, layout, image, region, window):
            read = self.reader.read

            def told(crop, scale):
                ocr.next = screen.names[i]
                reading = read(crop, scale)
                ocr.next = None
                return reading

            self.reader.read = told
            try:
                return super()._slot(i, visible, layout, image, region, window)
            finally:
                self.reader.read = read

    return Scanner(ocr, matcher, window_finder=lambda: screen.window, grabber=screen.grab), ocr
