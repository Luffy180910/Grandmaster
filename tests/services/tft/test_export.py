"""导出成 CSV：Excel 打得开、不乱码；写不了的时候，原来的文件还是好的。"""

import csv

import pytest

from grandmaster.services.tft.export import export, rounds_path

GAMES = [["名次", "阵容", "剩余金币"], [1, "K/DA 阿狸", None], [8, '带"引号"，和, 逗号', 0]]
ROUNDS = [["阶段", "回合"], [2, 1]]


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.reader(f))


def test_two_files_that_excel_can_read(tmp_path):
    path = tmp_path / "对局 2026-12-24.csv"
    export(path, GAMES, ROUNDS)
    assert path.read_bytes().startswith(b"\xef\xbb\xbf") and b"\r\n" in path.read_bytes()  # 没有 BOM，Excel 里中文是乱码
    assert read(path) == [["名次", "阵容", "剩余金币"], ["1", "K/DA 阿狸", ""], ["8", '带"引号"，和, 逗号', "0"]]
    assert read(tmp_path / "对局 2026-12-24-每回合.csv") == [["阶段", "回合"], ["2", "1"]]
    export(path, GAMES[:1], ROUNDS)  # 再导出一次，换掉原来的
    assert read(path) == GAMES[:1] and len(list(tmp_path.iterdir())) == 2


def test_nothing_changes_when_one_file_cannot_be_written(tmp_path):
    """只有一个在 Excel 里开着，也不能换掉一个、留下另一个旧的。"""
    path = tmp_path / "对局.csv"
    path.write_text("原来的", encoding="utf-8")
    rounds_path(path).mkdir()  # 用一个同名的文件夹代替打不开的文件
    with pytest.raises(OSError):
        export(path, GAMES, ROUNDS)
    assert path.read_text(encoding="utf-8") == "原来的" and len(list(tmp_path.iterdir())) == 2


def test_missing_folder(tmp_path):
    with pytest.raises(OSError):
        export(tmp_path / "没有这个文件夹" / "对局.csv", GAMES, ROUNDS)
    assert list(tmp_path.iterdir()) == []
