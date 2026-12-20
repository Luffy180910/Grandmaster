import json
import subprocess
import sys
from pathlib import Path

from hexaram.config import PROFILE_VERSION, Settings
from hexaram.data import Dataset
from hexaram.data.bundled import bundled_data_root, bundled_seq
from tests.test_source import make_repo

ROOT = Path(__file__).resolve().parents[1]


def test_old_default_profile_is_migrated(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"nickname": "Luffy180910", "motto": "期望值优先，方差随缘", "band": "high"}), encoding="utf-8")
    s = Settings.load(path)
    assert s.nickname == "Luffy" and s.motto == "lpl救世主-✌️神"
    assert s.band == "high"
    assert s.profile_version == PROFILE_VERSION


def test_custom_profile_is_kept(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"nickname": "别人", "motto": "自己写的"}), encoding="utf-8")
    s = Settings.load(path)
    assert s.nickname == "别人" and s.motto == "自己写的"


def test_settings_roundtrip(tmp_path):
    path = tmp_path / "settings.json"
    Settings(nickname="Luffy", accent="#A48BE0").save(path)
    s = Settings.load(path)
    assert s.nickname == "Luffy" and s.accent == "#A48BE0"


def test_bundle_data_script(tmp_path, monkeypatch):
    repo, _, _ = make_repo(tmp_path, seq=12)
    (repo / "LICENSE").write_text("CC BY-NC 4.0", encoding="utf-8")
    dest = tmp_path / "out" / "data"
    notes = tmp_path / "notes.md"
    out = subprocess.run(
        [sys.executable, str(ROOT / "packaging" / "bundle_data.py"), str(repo), str(dest), "--notes", str(notes)],
        capture_output=True, text=True, encoding="utf-8", check=True,
        env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"},
    ).stdout
    assert "TAG_SUFFIX=data12" in out
    assert (dest / "LICENSE").exists() and (dest / "数据说明.txt").exists()
    assert "CC BY-NC 4.0" in notes.read_text(encoding="utf-8")
    monkeypatch.setenv("HEXARAM_BUNDLED_DATA", str(dest))
    assert bundled_data_root() == dest
    assert bundled_seq(dest) == 12
    manifest = json.loads((dest / "latest.json").read_text(encoding="utf-8"))
    ds = Dataset.load(dest / manifest["path"], band="high")
    assert ds.band == "high" and ds.champion_by_name("强英雄")
