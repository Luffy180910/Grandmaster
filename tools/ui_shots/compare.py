"""和以前那次的图比，哪几张变了。整理代码时用来确认界面一点没变。"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageChops


def compare(before: Path, after: Path) -> list[str]:
    old, new = ({f.name: f for f in folder.glob("*.png")} for folder in (before, after))
    out = [f"{name}：以前没有" for name in sorted(new.keys() - old.keys())]
    out += [f"{name}：现在没有了" for name in sorted(old.keys() - new.keys())]
    for name in sorted(old.keys() & new.keys()):
        a, b = (Image.open(files[name]).convert("RGB") for files in (old, new))
        if a.size != b.size:
            out.append(f"{name}：大小从 {a.size[0]}×{a.size[1]} 变成 {b.size[0]}×{b.size[1]}")
        elif box := ImageChops.difference(a, b).getbbox():
            out.append(f"{name}：({box[0]}, {box[1]}) 到 ({box[2]}, {box[3]}) 不一样")
    return out
