"""在 Windows 上用真正的识别流程测正确率：现画选海克斯的界面，把 238 个名字轮流放上去认一遍。

需要中文 OCR 组件。画面是现画的（卡框尺寸和颜色照真实截图），不含游戏画面。
用法：python tools/ocr_check.py <augments.json>
认错一张、或者没认出来的超过 1% 就算没通过。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

INK, FACE = (240, 236, 222), (1, 15, 16)  # 真实截图里卡名和卡面的颜色
SILVER, GOLD = (139, 139, 139), (218, 192, 158)


def draw_screen(names: list[str], font_path: str, height: int, glow: bool):
    """一整屏：几张卡、名字、说明文字。glow 模拟重随时的金色特效还没散完。"""
    from PIL import Image, ImageDraw, ImageFont

    k = height / 1080
    img = Image.new("RGB", (round(1920 * k), height), (40, 28, 52))
    d = ImageDraw.Draw(img)
    big, small = ImageFont.truetype(font_path, round(20 * k)), ImageFont.truetype(font_path, round(14 * k))
    for i, name in enumerate(names):
        cx = 960 + (i - (len(names) - 1) / 2) * 368
        d.rectangle([v * k for v in (cx - 160, 192, cx + 159, 719)], fill=GOLD if i % 2 else SILVER)
        d.rectangle([v * k for v in (cx - 139, 213, cx + 138, 698)], fill=FACE)
        d.text((cx * k, 445 * k), name, font=big, fill=INK, anchor="mm")
        d.text((cx * k, 510 * k), "你的装备和强化符文伤害提升", font=small, fill=(170, 170, 165), anchor="mm")
        if glow:
            box = [round(v * k) for v in (cx - 138, 425, cx + 138, 465)]
            part = img.crop(box)
            img.paste(Image.blend(part, Image.new("RGB", part.size, (120, 85, 30)), 0.35), box)
    return img


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    from grandmaster.geometry import Rect
    from grandmaster.vision.aram.scanner import CardScanner
    from grandmaster.vision.matcher import AugmentMatcher, normalize
    from grandmaster.vision.ocr import WindowsOcrBackend

    names = {int(k): v["name"] for k, v in json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig")).items()}
    engine, matcher = WindowsOcrBackend("zh-Hans-CN"), AugmentMatcher(names)
    fonts = [str(p) for p in (Path("C:/Windows/Fonts/msyhbd.ttc"), Path("C:/Windows/Fonts/simsun.ttc"),
                              *sorted(Path("fonts").glob("*.[ot]tf"))) if p.exists()]
    cases = [(f, 1080, False, 3) for f in fonts]
    cases += [(fonts[-1], 1440, False, 3), (fonts[-1], 900, False, 3), (fonts[-1], 1080, False, 4),
              (fonts[0], 1080, True, 3), (fonts[-1], 1080, True, 3)]
    total = unread = 0
    wrong: list[str] = []
    for font, height, glow, count in cases:
        window = Rect(0, 0, round(1920 * height / 1080), height)
        screen: list = [None]
        scanner = CardScanner(engine, matcher, window_finder=lambda w=window: w,
                              grabber=lambda r, s=screen: s[0].crop((r.left, r.top, r.right, r.bottom)))
        ids, ms, missed = list(names), [], []
        for start in range(0, len(ids), count):
            group = [names[i] for i in (ids[start:start + count] + ids[:count])[:count]]
            screen[0] = draw_screen(group, font, height, glow)
            result = scanner.scan()
            ms.append(result.elapsed_ms)
            for _ in range(3):  # 程序里没认出来也会再试几次
                if all(s.card for s in result.slots) and result.slots:
                    break
                result = scanner.scan()
            slots = result.slots or [None] * count
            for name, slot in zip(group, slots):
                total += 1
                if slot is None or slot.card is None:
                    missed.append(f"{name}（{'没看到卡框' if slot is None else slot.texts}）")
                elif normalize(slot.card.name) != normalize(name):
                    wrong.append(f"{name} 认成 {slot.card.name}")
        unread += len(missed)
        ms.sort()
        print(f"{Path(font).stem} {height}p {count} 张{' 带特效' if glow else ''}：没认出来 {len(missed)}；"
              f"认全一屏中位 {ms[len(ms) // 2]:.0f} ms，最慢 {ms[-1]:.0f} ms", *missed, sep="\n    ")
    print(f"一共 {total} 张：认错 {len(wrong)}，没认出来 {unread}", *wrong, sep="\n    ")
    return 1 if wrong or unread > total * 0.01 else 0


if __name__ == "__main__":
    raise SystemExit(main())
