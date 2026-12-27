"""真的更新一次（packaging/try_update.py）。更新程序只能在 Windows 上跑，这里只看挑哪几个版本来试、摆出来的样子对不对。"""

import zipfile

import pytest

from grandmaster.system.update_sources import SOURCES
from tests.packaging.fakes import FEED, full, github_release


def old_channel(v):
    """改名以前的版本：清单叫 releases.win.json。"""
    release = github_release(v)
    release["files"]["releases.win.json"] = release["files"].pop(FEED)
    return release


@pytest.mark.parametrize("releases, installed, portable", [
    ([github_release("0.31.29"), github_release("0.30.29"), old_channel("0.29.29")], "0.30.29", False),
    ([github_release("0.30.29"), old_channel("0.29.29")], "0.30.29", True),  # 上一版收不到，装成更早的免安装版
])
def test_starts_from_a_version_that_can_get_the_update(world, monkeypatch, releases, installed, portable):
    import try_update

    seen = []
    monkeypatch.setattr(try_update, "attempt", lambda what, names, old, new, back=False, portable=False:
                        seen.append((old.name, new.name, portable)) or True)
    world.github = releases
    assert try_update.main() == 0
    assert seen == [(full(installed), full(releases[0]["tag_name"][1:]), portable)] * len(SOURCES)


def test_portable_version_has_nothing_to_build_on(world, tmp_path):
    import try_update

    package = tmp_path / full("0.30.29")
    with zipfile.ZipFile(package, "w") as z:
        z.writestr(try_update.UPDATER, "exe")
        z.writestr("lib/app/sq.version", "<id>App</id><version>0.30.29</version><channel>windows</channel>")
    for portable, version, left in ((False, "0.30.29", [package.name]), (True, "0.0.1", [])):
        root = tmp_path / str(portable)
        try_update.pretend_installed(package, root, portable)
        assert try_update.installed_version(root) == version and [p.name for p in (root / "packages").iterdir()] == left
