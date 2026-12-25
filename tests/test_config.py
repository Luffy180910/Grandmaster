"""设置的保存和默认值迁移。"""

import json

from grandmaster.config import PROFILE_VERSION, Settings


def test_old_default_profile_is_migrated(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"nickname": "Luffy180910", "motto": "期望值优先，方差随缘", "band": "high"}), encoding="utf-8")
    s = Settings.load(path)
    assert s.nickname == "Luffy" and s.motto == "lpl救世主-✌️神"
    assert s.band == "high"
    assert s.profile_version == PROFILE_VERSION


def test_auto_update_default_restored_after_upgrade(tmp_path):
    path = tmp_path / "settings.json"
    # 0.3.2 保存的默认值（关闭）升级后恢复为打开
    path.write_text(json.dumps({"auto_update_data": False, "profile_version": 3, "nickname": "Luffy"}), encoding="utf-8")
    s = Settings.load(path)
    assert s.auto_update_data is True and s.profile_version == PROFILE_VERSION
    # 更早的版本本来就是打开的
    path.write_text(json.dumps({"auto_update_data": True, "profile_version": 2}), encoding="utf-8")
    assert Settings.load(path).auto_update_data is True
    # 新版本里自己关掉的不动
    # 0.10 默认深色，0.11 起默认浅色：旧默认值换成新的；之后自己选的深色不动
    assert Settings().appearance == "light"
    path.write_text(json.dumps({"appearance": "dark", "profile_version": 4}), encoding="utf-8")
    assert Settings.load(path).appearance == "light"
    path.write_text(json.dumps({"appearance": "dark", "profile_version": 5}), encoding="utf-8")
    assert Settings.load(path).appearance == "dark"
    path.write_text(json.dumps({"auto_update_data": False, "profile_version": PROFILE_VERSION}), encoding="utf-8")
    assert Settings.load(path).auto_update_data is False


def test_new_default_accent_replaces_only_the_old_default(tmp_path):
    """换了界面的样子，默认的强调色跟着换；自己挑过别的颜色、换完以后又挑回三蓝的都不动。"""
    path = tmp_path / "settings.json"
    for saved, version, expected in (("#58C4DD", 5, "#7198CA"), ("#58C4DD", 6, "#7198CA"), ("#D4A35E", 5, "#D4A35E"),
                                     ("#58C4DD", PROFILE_VERSION, "#58C4DD")):
        path.write_text(json.dumps({"accent": saved, "profile_version": version}), encoding="utf-8")
        assert Settings.load(path).accent == expected, (saved, version)


def test_custom_profile_is_kept(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"nickname": "别人", "motto": "自己写的"}), encoding="utf-8")
    s = Settings.load(path)
    assert s.nickname == "别人" and s.motto == "自己写的"


def test_features_turn_on_after_upgrade_unless_turned_off_later(tmp_path):
    """v0.29 起自动接受、快捷发话、查队友战绩、云顶记录默认开启；旧版默认值升级后自动迁移，之后手动关掉的保持关闭。"""
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"nickname": "Luffy", "profile_version": 7}), encoding="utf-8")
    s = Settings.load(path)
    assert (s.auto_accept, s.lookup_players, s.quick_chat, s.tft_record) == (True, True, True, True)
    path.write_text(json.dumps({"auto_accept": False, "profile_version": PROFILE_VERSION}), encoding="utf-8")
    assert Settings.load(path).auto_accept is False


def test_trial_builds_stay_off_after_upgrade(tmp_path):
    """试用版是给作者用的，别人升级上来不能变成打开的。"""
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"nickname": "Luffy", "profile_version": 1}), encoding="utf-8")
    assert Settings.load(path).trial_builds is False


def test_settings_roundtrip(tmp_path):
    path = tmp_path / "settings.json"
    Settings(nickname="Luffy", accent="#A48BE0").save(path)
    s = Settings.load(path)
    assert s.nickname == "Luffy" and s.accent == "#A48BE0"
