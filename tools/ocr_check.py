"""用现画的卡名测 Windows 自带中文识别：238 个名字 × 几种字体、分辨率和特效 × 每种处理方式。

只在 Windows 上运行（需要中文 OCR 组件）。图片是现画的，不含游戏画面。
用法：python tools/ocr_check.py <augments.json> [输出原始读数.json]
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

INK, PAPER = (240, 236, 222), (1, 15, 16)  # 真实截图里卡名和卡面的颜色


def draw_name(name: str, font_path: str, height: int, glow: bool):
    """一张卡的名字那一格，大小和真实截图一样；glow 模拟重随时的金色特效。"""
    from PIL import Image, ImageDraw, ImageFont

    k = height / 1080
    size = (round(280 * k), round(34 * k))
    img = Image.new("RGB", size, PAPER)
    ImageDraw.Draw(img).text((size[0] / 2, size[1] / 2), name, font=ImageFont.truetype(font_path, round(20 * k)), fill=INK, anchor="mm")
    if glow:
        gold = Image.new("RGB", size, (190, 130, 40))
        d = ImageDraw.Draw(gold)
        for y in range(0, size[1], 4):
            d.line((0, y, size[0], y), fill=(150, 100, 30))
        img = Image.blend(img, gold, 0.55)
    return img


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    from hexaram.vision.ink import VARIANTS
    from hexaram.vision.ocr import WindowsOcrBackend

    names = {int(k): v["name"] for k, v in json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig")).items()}
    engine = WindowsOcrBackend("zh-Hans-CN")
    fonts = [str(p) for p in (Path("C:/Windows/Fonts/msyhbd.ttc"), Path("C:/Windows/Fonts/simsun.ttc"),
                              *sorted(Path("fonts").glob("*.[ot]tf"))) if p.exists()]
    cases = [(f, 1080, False) for f in fonts] + [(fonts[-1], 1440, False), (fonts[-1], 900, False), (fonts[0], 1080, True), (fonts[-1], 1080, True)]
    raw = {}
    for font, height, glow in cases:
        key = f"{Path(font).stem}|{height}|{'特效' if glow else '普通'}"
        raw[key] = {}
        t0 = time.perf_counter()
        for i, name in names.items():
            img = draw_name(name, font, height, glow)
            raw[key][i] = ["".join(ln.text for ln in engine.recognize(v.make(img, 1080 / height).convert("RGB"))).replace(" ", "")
                           for v in VARIANTS]
        print(key, f"每次 {(time.perf_counter() - t0) * 1000 / len(names) / len(VARIANTS):.0f} ms")
    text = json.dumps(raw, ensure_ascii=False, separators=(",", ":"))
    if len(sys.argv) > 2:
        Path(sys.argv[2]).write_text(text, encoding="utf-8")
    for s in range(0, len(text), 3000):
        print("RAW " + text[s:s + 3000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
