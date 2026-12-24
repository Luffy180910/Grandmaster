"""在 Windows 上测云顶选海克斯的界面：把国服全部海克斯名轮流放上去，用真正的识别流程认一遍。

画面照真机截图的尺寸和颜色现画，不含游戏画面。用法：python tools/ocr_check_tft.py <grandmaster tft 的缓存目录>
认错超过 0.5%、或者没认出来超过 3% 就算没通过。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


def draw(names: list[str], font_path: str, width: int, height: int, stage: str):
    from PIL import Image, ImageDraw, ImageFont

    from grandmaster.geometry import Rect
    from grandmaster.vision.tft.cards import cards as tft

    window = Rect(0, 0, width, height)
    k = tft.scale_of(window)
    img = Image.new("RGB", (width, height), (45, 50, 70))
    d = ImageDraw.Draw(img)

    def box(x, y, w, h, color):
        r = tft.place(window, x, y, w, h)
        d.rectangle((r.left, r.top, r.right - 1, r.bottom - 1), fill=color)

    name_font, text_font, stage_font = (ImageFont.truetype(font_path, round(px * k)) for px in (22, 17, 22))
    for i, name in enumerate(names):
        c = tft._center(i)
        box(c - 150, tft.CARD_TOP, 300, 520, (150, 120, 220))
        box(c - 136, tft.CARD_TOP + 20, 272, 480, (8, 6, 16))
        at = tft.place(window, c, tft.NAME_Y, 1, 1)
        d.text((at.left, at.top), name, font=name_font, fill=(240, 236, 222), anchor="mm")
        d.text((at.left, at.top + 44 * k), "战斗开始12秒后，你的队伍", font=text_font, fill=(215, 212, 205), anchor="mm")
    r = tft.place(window, 733, 2, 86, 36, down=0)
    d.rectangle((r.left, r.top, r.right, r.bottom), fill=(14, 22, 30))
    d.text((r.left + 50 * k, r.top + 17 * k), stage, font=stage_font, fill=(200, 198, 190), anchor="mm")
    return img, window


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    from grandmaster.data.tft.local import load_local
    from grandmaster.services.tft.recorder import augment_names
    from grandmaster.vision.matcher import AugmentMatcher, tft_family, tft_key, tft_marks
    from grandmaster.vision.ocr import create_backend
    from grandmaster.vision.tft.cards import TftScanner

    catalog = load_local((Path(sys.argv[1]),))[0]
    ids, names = augment_names(catalog)
    engine = create_backend("auto")
    fonts = [str(p) for p in (Path("C:/Windows/Fonts/msyhbd.ttc"), *sorted(Path("fonts").glob("*.[ot]tf"))) if p.exists()]
    cases = [(f, 1920, 1080) for f in fonts] + [(fonts[-1], 2560, 1440), (fonts[-1], 1600, 900), (fonts[-1], 1920, 1200)]
    total = 0
    wrong, missed_all, stages = [], [], 0
    screens = 0
    for font, width, height in cases:
        order, missed, now = list(names), [], [None]
        scanner = TftScanner(engine, AugmentMatcher(names, key=tft_key, marks=tft_marks, family=tft_family),
                             grabber=lambda r, n=now: n[0].crop((r.left, r.top, r.right, r.bottom)), clock=lambda: 0.0)
        for k in range(0, len(order), 3):
            group = (order[k:k + 3] + order[:3])[:3]
            stage = f"{2 + k // 3 % 4}-{1 + k // 3 % 7}"
            now[0], window = draw([names[i] for i in group], font, width, height, stage)
            scanner._forget()
            scanner._rest_until = 0.0
            got = None
            for _ in range(3):
                got = scanner.look(window) or got
            screens += 1
            stages += got is not None and got.stage == stage
            for want, have in zip(group, got.names if got else (None,) * 3, strict=True):
                total += 1
                if have is None:
                    missed.append(names[want])
                elif have != want:
                    wrong.append(f"{names[want]} 认成 {names[have]}（{Path(font).stem} {height}p）")
        missed_all += missed
        print(f"{Path(font).stem} {width}×{height}：没认出来 {len(missed)} 个", "、".join(missed))
    print(f"{engine.name}，{len(names)} 个名字，一共 {total} 张：认错 {len(wrong)}，没认出来 {len(missed_all)}；回合认对 {stages}/{screens}",
          *wrong, sep="\n    ")
    return 1 if len(wrong) > total * 0.005 or len(missed_all) > total * 0.03 else 0


if __name__ == "__main__":
    raise SystemExit(main())
