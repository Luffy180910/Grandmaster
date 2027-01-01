"""在 Mac 上发正式版（tools/release_mac.py）：只测自己写的判断，打包和上传要真的工具，测不了。"""

import pytest

from tests.packaging.fakes import ROOT


@pytest.fixture
def mac(monkeypatch):
    for folder in ("tools", "packaging"):
        monkeypatch.syspath_prepend(str(ROOT / folder))
    import mirror_cnb

    import release_mac

    for name in ("GITHUB_REPO", "README"):  # 测完放回去，别的测试还要用
        monkeypatch.setattr(mirror_cnb, name, getattr(mirror_cnb, name))
    return release_mac, mirror_cnb


@pytest.mark.parametrize("url, repo", [
    ("https://github.com/Luffy180910/hex-aram-assistant.git", "Luffy180910/hex-aram-assistant"),
    ("git@github.com:Luffy180910/Grandmaster.git", "Luffy180910/Grandmaster"),
    ("https://cnb.cool/Luffy180910/Grandmaster.git", ""),
])
def test_source_repo_from_origin(mac, url, repo):
    assert mac[0].repo_of(url) == repo


def test_mirror_goes_to_the_chosen_repos(mac, monkeypatch):
    """发到单独的发行版仓库时，同步到国内也从那里拿，首页的下载链接跟着换。"""
    release_mac, mirror_cnb = mac
    seen = []
    monkeypatch.setattr(mirror_cnb, "sync_to", lambda target, token, dry_run: seen.append((target, mirror_cnb.GITHUB_REPO)) or 0)
    assert release_mac.mirror("me/gm-releases", "me/gm-cn", "token") == 0
    assert seen == [(("me/gm-cn", "https://cnb.cool/me/gm-cn/-/releases", "https://cnb.cool/me/gm-cn.git"), "me/gm-releases")]
    assert "https://cnb.cool/me/gm-cn/-/releases/latest/download/" in mirror_cnb.README


@pytest.mark.parametrize("answers, error", [
    ({"repos/me/gm": None}, "看不到"),
    ({"repos/me/gm": {"private": True}}, "私有"),
    ({"repos/me/gm": {"private": False}, "repos/me/gm/releases/tags/v0.32.29": {"id": 1}}, "已经有"),
])
def test_refuses_where_users_cannot_update(mac, monkeypatch, answers, error):
    """私有仓库里的 Release，使用者的软件不登录下载不到；已经有的版本不重发。"""
    release_mac, _ = mac
    monkeypatch.setattr(release_mac, "github", lambda method, path, token, body=None: answers.get(path))
    with pytest.raises(release_mac.PackError, match=error):
        release_mac.check_target("me/gm", "token", "v0.32.29")


def test_goes_ahead_on_a_public_repo(mac, monkeypatch):
    release_mac, _ = mac
    monkeypatch.setattr(release_mac, "github", lambda method, path, token, body=None: {"private": False} if path == "repos/me/gm" else None)
    release_mac.check_target("me/gm", "token", "v0.32.29")
