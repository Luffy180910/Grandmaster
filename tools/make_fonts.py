"""重新生成界面用的两套字体。只有要换字重、多收几个符号时才运行，结果要提交到仓库。

用法：python tools/make_fonts.py <放着两个源文件的目录>
需要先 pip install fonttools。源文件是 google/fonts 仓库里的可变字体：
ofl/hankengrotesk/HankenGrotesk[wght].ttf、ofl/jetbrainsmono/JetBrainsMono[wght].ttf，
存成 HankenGrotesk.ttf 和 JetBrainsMono.ttf。

- 每个字重单独一个文件：Windows 上按字重挑可变字体不可靠；
- 等宽字体去掉连字，不然箭头和不等号会变形；
- 弯引号、省略号、破折号、间隔号不收：界面几乎都是中文，这几个标点要用中文字体的。
"""

from __future__ import annotations

import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

ASSETS = Path(__file__).resolve().parents[1] / "src" / "grandmaster" / "ui" / "assets"
CHINESE_MARKS = {0x00B7}  # 间隔号；弯引号这些本来就不在下面的范围里
LATIN = {*range(0x20, 0x7F), *range(0xA0, 0x180), 0x2013, 0x2212, 0x2190, 0x2192} - CHINESE_MARKS
SYMBOLS = {0x2191, 0x2193, 0x2197, *range(0x2500, 0x25A0), *range(0x25A0, 0x2600)}  # 制表符和方块，只有等宽字体要
KEEP = ["kern", "mark", "mkmk", "ccmp", "locl"]
FONTS = {"HankenGrotesk": ({"Regular": 400, "Medium": 500, "SemiBold": 600}, LATIN),
         "JetBrainsMono": ({"Regular": 400, "Medium": 500}, LATIN | SYMBOLS)}


def main(source: Path) -> None:
    for name, (weights, glyphs) in FONTS.items():
        for style, weight in weights.items():
            font = TTFont(source / f"{name}.ttf", recalcTimestamp=False)
            font = instancer.instantiateVariableFont(font, {"wght": weight}, updateFontNames=True)
            options = subset.Options(layout_features=KEEP, name_IDs=["*"], notdef_outline=True, hinting=True)
            shrink = subset.Subsetter(options)
            shrink.populate(unicodes=glyphs)
            shrink.subset(font)
            path = ASSETS / f"{name}-{style}.ttf"
            font.save(path)
            print(f"{path.name}  {path.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
