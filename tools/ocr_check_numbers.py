"""在 Windows 上测读数字：0 到 120、八种字体、三种大小，用真正的识别流程读一遍。

画面是现画的，不含游戏画面。用法：python tools/ocr_check_numbers.py [字体目录]
认错超过 0.3%、或者没认出来超过 3% 就算没通过：没认出来的下次还会再看，认错的会记下来。
"""

from __future__ import annotations

import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

FONTS = ("msyhbd.ttc", "bahnschrift.ttf", "segoeuib.ttf", "arialbd.ttf", "timesbd.ttf", "cambriab.ttf")
SIZES = ((22, 1.0), (28, 1.0), (22, 0.8333))  # 1080p 下的字号、窗口是 1080p 的几倍


def draw(n: int, font_path: str, px: int, k: float):
    """深色底，稍微有点渐变，亮字描一圈黑边。"""
    from PIL import Image, ImageDraw, ImageFont

    w, h = round(74 * k), round(36 * k)
    img = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(img)
    for x in range(w):
        d.line((x, 0, x, h), fill=(14 + 30 * x // w, 22 + 26 * x // w, 34 + 24 * x // w))
    font = ImageFont.truetype(font_path, round(px * k))
    d.text((w / 2, h / 2), str(n), font=font, fill=(240, 236, 222), anchor="mm", stroke_width=1, stroke_fill=(6, 8, 12))
    return img


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    from hexaram.vision.ocr import create_backend
    from hexaram.vision.tft_hud import WAYS, parse_number, read_number

    engine = create_backend("auto")
    found = [Path("C:/Windows/Fonts") / f for f in FONTS] + sorted(Path(sys.argv[1] if len(sys.argv) > 1 else "fonts").glob("*.[ot]tf"))
    fonts = [p for p in found if p.exists()]
    total, wrong, missed, took = 0, [], Counter(), 0.0
    single = [Counter() for _ in WAYS]
    odd: Counter = Counter()
    for font in fonts:
        for px, k in SIZES:
            for n in range(121):
                img = draw(n, str(font), px, k)
                total += 1
                start = time.perf_counter()
                got = read_number(img, 1 / k, engine)
                took += time.perf_counter() - start
                if got is None:
                    missed[f"{font.stem} {px * k:.0f}px"] += 1
                elif got != n:
                    wrong.append(f"{n} 认成 {got}（{font.stem} {px * k:.0f}px）")
                if n % 4:
                    continue  # 每种方式单独读得怎么样，抽四分之一看
                for i, way in enumerate(WAYS):
                    text = " ".join(ln.text for ln in engine.recognize(way(img, 1 / k).convert("RGB")))
                    one = parse_number(text)
                    single[i]["对" if one == n else "错" if one is not None else "没读出来"] += 1
                    if one != n and len(odd) < 60:
                        odd[f"{n} → {text!r}"] += 1
    print(f"{engine.name}，{len(fonts)} 种字体，一共 {total} 个：认错 {len(wrong)}，没认出来 {sum(missed.values())}，"
          f"平均 {took / total * 1000:.0f} 毫秒")
    print("没认出来的：" + ("、".join(f"{k} {v}" for k, v in missed.most_common()) or "没有"))
    for i, c in enumerate(single):
        print(f"第 {i + 1} 种方式单独用：{dict(c)}")
    print("读得不对的原文：", *odd, sep="\n    ")
    print("认错的：", *wrong, sep="\n    ")
    return 1 if len(wrong) > total * 0.003 or sum(missed.values()) > total * 0.03 else 0


if __name__ == "__main__":
    raise SystemExit(main())
