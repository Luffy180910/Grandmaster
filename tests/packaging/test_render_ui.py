"""``tools/render_ui.py`` 逐个像素比的那一步：它说没有不一样，才敢不看图就合并。"""

import pytest

from tests.packaging.fakes import ROOT

Image = pytest.importorskip("PIL.Image")


def test_every_difference_is_listed(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "tools"))
    from ui_shots.compare import compare

    before, after = tmp_path / "before", tmp_path / "after"
    pictures = {"same": (before, after), "gone": (before,), "new": (after,), "dot": (before, after), "taller": (before, after)}
    for folder in (before, after):
        folder.mkdir()
    for name, folders in pictures.items():
        for folder in folders:
            img = Image.new("RGB", (20, 11 if (name, folder) == ("taller", after) else 10))
            if (name, folder) == ("dot", after):
                img.putpixel((7, 3), (0, 0, 1))
            img.save(folder / f"{name}.png")
    assert compare(before, after) == ["new.png：以前没有", "gone.png：现在没有了", "dot.png：(7, 3) 到 (8, 4) 不一样", "taller.png：大小从 20×10 变成 20×11"]
