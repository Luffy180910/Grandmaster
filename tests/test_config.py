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


def test_homepage_migrates_to_download_page(tmp_path):
    """旧默认主页迁移到新的 Grandmaster 下载页；用户自己改过或已迁移过的不动。"""
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"homepage": "https://luffy180910.github.io", "profile_version": 8}), encoding="utf-8")
    assert Settings.load(path).homepage == "https://luffy-d.me/projects/hex-aram-assistant/"
    path.write_text(json.dumps({"homepage": "https://example.com", "profile_version": 8}), encoding="utf-8")
    assert Settings.load(path).homepage == "https://example.com"
    path.write_text(json.dumps({"homepage": "https://luffy180910.github.io", "profile_version": PROFILE_VERSION}), encoding="utf-8")
    assert Settings.load(path).homepage == "https://luffy180910.github.io"


def test_settings_roundtrip(tmp_path):
    path = tmp_path / "settings.json"
    Settings(nickname="Luffy", accent="#A48BE0").save(path)
    s = Settings.load(path)
    assert s.nickname == "Luffy" and s.accent == "#A48BE0"


# ---------------------------------------------------------------------- 改名后搬文件夹
def _old_folders(tmp_path, monkeypatch, platform="win32"):
    import grandmaster.config as config

    monkeypatch.setattr(config.sys, "platform", platform)
    for name in ("APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME", "XDG_DATA_HOME"):
        monkeypatch.setenv(name, str(tmp_path / name))
    old = tmp_path / ("APPDATA" if platform == "win32" else "XDG_CONFIG_HOME") / (
        config.OLD_DIR_NAME if platform == "win32" else config._OLD_OTHER_DIR_NAME)
    old.mkdir(parents=True)
    (old / "settings.json").write_text('{"nickname": "我"}', encoding="utf-8")
    return config, old


def test_old_folders_move_to_the_new_names(tmp_path, monkeypatch):
    config, old = _old_folders(tmp_path, monkeypatch)
    data = tmp_path / "LOCALAPPDATA" / "HexAram"
    (data / "data").mkdir(parents=True)
    (data / "aram-record.json").write_text("[1]", encoding="utf-8")
    assert config.app_config_dir() == tmp_path / "APPDATA" / "Grandmaster"
    assert Settings.load(config.app_config_dir() / "settings.json").nickname == "我"
    assert (config.app_data_dir() / "aram-record.json").read_text(encoding="utf-8") == "[1]"
    assert config.app_data_dir() == tmp_path / "LOCALAPPDATA" / "GrandmasterData"  # 不能和安装目录 Grandmaster 同名
    assert not old.exists() and not data.exists()


def test_new_folder_wins_and_old_one_is_left_alone(tmp_path, monkeypatch):
    config, old = _old_folders(tmp_path, monkeypatch)
    new = tmp_path / "APPDATA" / "Grandmaster"
    new.mkdir(parents=True)
    assert config.app_config_dir() == new and not (new / "settings.json").exists() and old.exists()


def test_copies_when_the_old_folder_cannot_be_renamed(tmp_path, monkeypatch):
    """旧版软件还开着时改不了名：复制一份，旧的不动。"""
    config, old = _old_folders(tmp_path, monkeypatch)

    def refuse(self, target):
        raise PermissionError("正在使用")

    monkeypatch.setattr(config.Path, "rename", lambda self, target: refuse(self, target) if self == old else
                        __import__("os").rename(self, target))
    new = config.app_config_dir()
    assert (new / "settings.json").read_text(encoding="utf-8") == '{"nickname": "我"}' and old.exists()
    assert not new.with_name("Grandmaster.moving").exists()


def test_old_folders_move_off_windows_too(tmp_path, monkeypatch):
    config, old = _old_folders(tmp_path, monkeypatch, platform="linux")
    assert config.app_config_dir() == tmp_path / "XDG_CONFIG_HOME" / "grandmaster"
    assert (config.app_config_dir() / "settings.json").exists() and not old.exists()
