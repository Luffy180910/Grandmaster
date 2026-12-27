"""出错记录怎么存、怎么打包、留多少。"""

import zipfile

from grandmaster.data.reports import KEEP, Report, Reports


def test_comes_back_after_restart_and_skips_broken_ones(tmp_path):
    store = Reports(tmp_path)
    store.add(Report("20261226-190000", 1.0, "大乱斗游戏中", "甲"))
    store.add(Report("20261226-190100", 2.0, "", "乙"))
    (tmp_path / "20261226-190200").mkdir()
    (tmp_path / "20261226-190200" / "report.json").write_text("{坏的", encoding="utf-8")
    assert Reports(tmp_path).items == store.items and [r.what for r in store.items] == ["乙", "甲"]


def test_two_in_one_second_do_not_overwrite(tmp_path):
    store = Reports(tmp_path)
    first = store.new_id(1000.0)
    store.add(Report(first, 1000.0))
    assert store.new_id(1000.0) == f"{first}-2"


def test_keeps_only_the_latest(tmp_path):
    store = Reports(tmp_path)
    for i in range(KEEP + 2):
        store.add(Report(f"20261226-19{i:04}", float(i)))
    assert len(store.items) == KEEP and not store.path("20261226-190001").exists() and store.path("20261226-190002").exists()


def test_packs_everything_into_one_file_and_clears(tmp_path):
    store = Reports(tmp_path)
    store.add(Report("a", 1.0))
    (store.path("a") / "screen.jpg").write_bytes(b"x")
    (tmp_path / "别的.txt").write_text("不是我的", encoding="utf-8")
    old = store.pack(["a"], 1000.0)
    new = store.pack(["a"], 2000.0)
    assert not old.exists() and [p.name for p in tmp_path.glob("Grandmaster-*")] == [new.name]
    assert sorted(zipfile.ZipFile(new).namelist()) == ["a/report.json", "a/screen.jpg"]
    store.clear()
    assert not store.items and [p.name for p in tmp_path.iterdir()] == ["别的.txt"]
