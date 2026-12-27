"""记下的问题存在本机的样子。"""

import json
import zipfile

from grandmaster.data.feedback.reports import KEEP_SENT, REPORT, Report, Reports, pack


def put(store: Reports, name: str, **more) -> Report:
    store.path(name).mkdir(parents=True)
    report = Report(name, 1.0, "大乱斗游戏中", **more)
    store.put(report)
    return report


def test_survives_reopening_and_skips_broken_ones(tmp_path):
    store = Reports(tmp_path)
    put(store, "20261226-100000", note="面板挡住了技能")
    put(store, "20261226-110000")
    put(store, "20261226-120000")
    (tmp_path / "20261226-120000" / REPORT).write_text("{坏的", encoding="utf-8")
    raw = json.loads((tmp_path / "20261226-110000" / REPORT).read_text(encoding="utf-8"))
    (tmp_path / "20261226-110000" / REPORT).write_text(json.dumps({**raw, "以后加的": 1}), encoding="utf-8")
    again = Reports(tmp_path)
    assert [r.id for r in again.items] == ["20261226-110000", "20261226-100000"]
    assert again.items[1].note == "面板挡住了技能"


def test_two_in_the_same_second(tmp_path):
    store = Reports(tmp_path)
    first = store.new_id(0)
    store.path(first).mkdir()
    assert store.new_id(0) == f"{first}-2"


def test_a_changed_note_has_to_be_sent_again(tmp_path):
    store = Reports(tmp_path)
    report = put(store, "a", note="旧的")
    store.mark_sent(report, 5.0)
    assert store.get("a").sent == 5.0 and not store.write_note("a", "旧的")
    assert store.write_note("a", "新的") and store.get("a").sent == 0
    store.mark_sent(report, 6.0)  # 传的还是改之前的
    assert store.get("a").sent == 0


def test_only_sent_ones_are_cleared_away(tmp_path):
    store = Reports(tmp_path)
    put(store, "000")
    for i in range(1, KEEP_SENT + 3):
        store.mark_sent(put(store, f"{i:03}"), 5.0)
    assert len(store.items) == KEEP_SENT + 1 and store.get("000") and not store.get("001") and not store.path("001").exists()


def test_deletes_only_what_it_lists(tmp_path):
    store = Reports(tmp_path / "feedback")
    put(store, "a")
    for odd in ("", ".", "..", "b"):
        store.delete(odd)
    assert store.path("a").exists()
    store.delete("a")
    assert not store.path("a").exists() and store.items == []


def test_pack(tmp_path):
    folder = tmp_path / "a"
    folder.mkdir()
    (folder / "state.json").write_text("{}", encoding="utf-8")
    (folder / "state.json.tmp").write_text("{", encoding="utf-8")
    pack(folder, tmp_path / "a.zip")
    assert zipfile.ZipFile(tmp_path / "a.zip").namelist() == ["state.json"]
