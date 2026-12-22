"""用合成的卡名测 Windows 自带中文识别的正确率：同一批名字，比较不同的截图和处理方式。

只在 Windows 上运行（需要中文 OCR 组件）。图片是现画的，不含游戏画面。
用法：python tools/ocr_check.py <augments.json>
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

INK, PAPER = (240, 236, 222), (1, 15, 16)  # 真实截图里卡名和卡面的颜色


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

    from hexaram.vision.matcher import AugmentMatcher, normalize
    from hexaram.vision.ocr import WindowsOcrBackend

    names = {int(k): v["name"] for k, v in json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig")).items()}
    matcher = AugmentMatcher(names)
    engine = WindowsOcrBackend("zh-Hans-CN")
    fonts = [p for p in ("msyhbd.ttc", "simhei.ttf", "Dengb.ttf", "simsun.ttc") if Path("C:/Windows/Fonts", p).exists()]
    print("字体：", fonts)

    def crop(name: str, font: str):
        """一张卡的名字那一格：280×36，字高约 20 像素，和 1080p 的真实截图一样大。"""
        img = Image.new("RGB", (280, 36), PAPER)
        f = ImageFont.truetype(f"C:/Windows/Fonts/{font}", 20)
        d = ImageDraw.Draw(img)
        d.text((140, 18), name, font=f, fill=INK, anchor="mm")
        return img

    def plain(img, k):
        return img.resize((img.width * k, img.height * k), Image.LANCZOS)

    def ink(img, k):
        """白字黑底 → 黑字白底：取三个通道里最小的，金色特效的蓝色很低，会被压暗，白字不受影响。"""
        r, g, b = img.split()
        low = ImageChops.darker(ImageChops.darker(r, g), b)
        return ImageOps.invert(ImageOps.autocontrast(low.resize((img.width * k, img.height * k), Image.LANCZOS))).convert("RGB")

    def pad(img, px):
        return ImageOps.expand(img, px, fill=img.getpixel((0, 0)))

    def twice(img):
        """把字所在的部分并排放两遍，让两个字的名字变成四个字的一行。"""
        box = ImageOps.invert(img.convert("L")).point(lambda v: 255 if v > 90 else 0).getbbox() or (0, 0, *img.size)
        w = box[2] - box[0]
        gap = max(8, img.height // 5)
        out = Image.new("RGB", (w * 2 + gap * 5, img.height), (255, 255, 255))
        part = img.crop((box[0], 0, box[2], img.height))
        out.paste(part, (gap * 2, 0))
        out.paste(part, (gap * 3 + w, 0))
        return out

    ways = {
        "原样": lambda i: plain(i, 1),
        "放大 2 倍": lambda i: plain(i, 2),
        "放大 3 倍": lambda i: plain(i, 3),
        "黑字白底 2 倍": lambda i: ink(i, 2),
        "黑字白底 3 倍": lambda i: ink(i, 3),
        "黑字白底 3 倍加白边": lambda i: pad(ink(i, 3), 40),
        "黑字白底 4 倍加白边": lambda i: pad(ink(i, 4), 40),
        "黑字白底 2 倍并排两遍": lambda i: pad(twice(ink(i, 2)), 20),
        "黑字白底 3 倍并排两遍": lambda i: pad(twice(ink(i, 3)), 30),
    }

    def read(img) -> str:
        return "".join(ln.text for ln in engine.recognize(img))

    def half(text: str) -> str:
        n = normalize(text)
        return n[: len(n) // 2] if len(n) % 2 == 0 and n[: len(n) // 2] == n[len(n) // 2:] else n

    ids = sorted(names)
    for font in fonts:
        print(f"\n== {font}")
        for title, fn in ways.items():
            ok = {"短": [0, 0], "长": [0, 0]}
            miss = []
            t0 = time.perf_counter()
            for i in ids:
                text = read(fn(crop(names[i], font)))
                if "两遍" in title:
                    text = half(text)
                m = matcher.match_text(text)
                good = m is not None and normalize(names[m[0]]) == normalize(names[i])
                k = "短" if len(normalize(names[i])) <= 3 else "长"
                ok[k][0] += good
                ok[k][1] += 1
                if not good:
                    miss.append(f"{names[i]}→{text or '空'}")
            ms = (time.perf_counter() - t0) * 1000 / len(ids)
            s, l = ok["短"], ok["长"]
            print(f"{title}：1~3 字 {s[0]}/{s[1]}，4 字以上 {l[0]}/{l[1]}，每张 {ms:.0f} ms；没对的：{'、'.join(miss[:10])}")

    # 现在的做法：三张卡连同说明文字一起，整张图识别
    d_font = ImageFont.truetype(f"C:/Windows/Fonts/{fonts[0]}", 13)
    n_font = ImageFont.truetype(f"C:/Windows/Fonts/{fonts[0]}", 20)
    got = {"短": [0, 0], "长": [0, 0]}
    for s in range(0, len(ids) - 2, 3):
        img = Image.new("RGB", (1612, 648), (40, 28, 52))
        d = ImageDraw.Draw(img)
        three = ids[s:s + 3]
        for i, cx in zip(three, (439, 807, 1175)):
            d.rectangle((cx - 160, 63, cx + 160, 590), fill=(139, 139, 139))
            d.rectangle((cx - 139, 84, cx + 139, 569), fill=PAPER)
            d.text((cx, 316), names[i], font=n_font, fill=INK, anchor="mm")
            d.text((cx, 385), "获得额外的攻击力和移动速度。", font=d_font, fill=INK, anchor="mm")
        found = {c.augment_id for c in matcher.detect(engine.recognize(img))}
        for i in three:
            k = "短" if len(normalize(names[i])) <= 3 else "长"
            got[k][0] += i in found
            got[k][1] += 1
    print(f"\n现在的做法（整张图）：1~3 字 {got['短'][0]}/{got['短'][1]}，4 字以上 {got['长'][0]}/{got['长'][1]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
