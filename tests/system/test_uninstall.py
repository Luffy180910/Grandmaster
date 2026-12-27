"""卸载：什么时候能卸载、怎么叫 Update.exe、哪些文件夹会删。"""

import pytest

from grandmaster import config
from grandmaster.system import uninstall


@pytest.fixture
def root(tmp_path, monkeypatch):
    """一个安装目录。"""
    folder = tmp_path / "Grandmaster"
    folder.mkdir()
    (folder / "Update.exe").write_bytes(b"")
    monkeypatch.setattr(uninstall, "install_root", lambda: folder)
    return folder


@pytest.fixture
def started(monkeypatch):
    calls = []
    monkeypatch.setattr(uninstall.subprocess, "Popen", lambda args, **kw: calls.append((args, kw)))
    return calls


@pytest.mark.parametrize("remove", [False, True])
def test_runs_the_updater_from_outside_the_install_folder(root, started, monkeypatch, remove):
    monkeypatch.setenv(uninstall.REMOVE_DATA, "1")  # 外面本来就有这个变量，也要听玩家这次选的
    assert uninstall.start(remove)
    [(args, kw)] = started
    assert args == [str(root / "Update.exe"), "--uninstall"]
    assert kw["cwd"] == root.parent  # 停在安装目录里，Windows 不让删
    assert (kw["env"].get(uninstall.REMOVE_DATA) == "1") is remove


def test_never_uninstalls_a_portable_copy(root, started):
    """Update.exe 会删掉程序所在的整个文件夹，免安装版可能就解压在桌面上。"""
    (root / ".portable").write_bytes(b"")
    assert uninstall.how_installed() == uninstall.PORTABLE
    assert not uninstall.start(True) and started == []


def test_says_so_when_it_cannot_start(root, monkeypatch):
    def refuse(*_args, **_kw):
        raise OSError("被杀毒软件拦了")

    monkeypatch.setattr(uninstall.subprocess, "Popen", refuse)
    assert uninstall.start(False) is False
    (root / "Update.exe").unlink()
    assert uninstall.how_installed() == ""


def test_records_are_removed_only_when_asked(tmp_path, monkeypatch):
    monkeypatch.setattr(config.sys, "platform", "win32")
    for name in ("APPDATA", "LOCALAPPDATA"):
        monkeypatch.setenv(name, str(tmp_path / name))
    mine = [tmp_path / "APPDATA" / "Grandmaster", tmp_path / "LOCALAPPDATA" / "GrandmasterData", tmp_path / "LOCALAPPDATA" / "HexAram"]
    others = [tmp_path / "APPDATA" / "Riot Games", tmp_path / "LOCALAPPDATA" / "Grandmaster"]  # 安装目录由 Update.exe 自己删
    for folder in mine + others:
        folder.mkdir(parents=True)
        (folder / "a.json").write_text("{}", encoding="utf-8")
    monkeypatch.delenv(uninstall.REMOVE_DATA, raising=False)
    uninstall.clean_up()  # 从 Windows 设置里卸载
    assert all(d.exists() for d in mine + others)
    monkeypatch.setenv(uninstall.REMOVE_DATA, "1")
    uninstall.clean_up()
    assert not any(d.exists() for d in mine) and all((d / "a.json").exists() for d in others)
