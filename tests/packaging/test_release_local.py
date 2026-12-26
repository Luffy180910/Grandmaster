"""本机发布（tools/release_local.py）：默认值和软件里的一样，换了发布的仓库，同步到国内也跟着换。"""

import pytest

from tests.packaging.fakes import ROOT


@pytest.fixture
def local(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "tools"))
    monkeypatch.syspath_prepend(str(ROOT / "packaging"))
    import mirror_cnb
    import release_local

    for name in ("GITHUB_REPO", "README"):  # 测完放回去，别的测试还要用
        monkeypatch.setattr(mirror_cnb, name, getattr(mirror_cnb, name))
    return release_local, mirror_cnb


def test_defaults_are_what_the_software_reads(local):
    from grandmaster.system.update_sources import CHANNEL, CNB_REPO, GITHUB_REPO
    from grandmaster.system.updater import PACK_ID

    found = local[0].info()
    assert (found["github"], found["cnb"], found["channel"], found["pack_id"]) == (GITHUB_REPO, CNB_REPO, CHANNEL, PACK_ID)
    assert found["vpk"]  # 读的是 release.yml 里的 VPK_VERSION，和 velopack 一样由 test_updater_versions_match 看着


def test_mirror_goes_to_the_chosen_repos(local, monkeypatch):
    release_local, mirror_cnb = local
    seen = []
    monkeypatch.setattr(mirror_cnb, "sync_to", lambda target, token, dry_run: seen.append((target, mirror_cnb.GITHUB_REPO, dry_run)) or 0)
    monkeypatch.delenv("CNB_TOKEN", raising=False)

    assert release_local.mirror("me/gm-releases", "me/gm-cn", dry_run=True) == 0
    assert seen == [(("me/gm-cn", "https://cnb.cool/me/gm-cn/-/releases", "https://cnb.cool/me/gm-cn.git"), "me/gm-releases", True)]
    assert "https://cnb.cool/me/gm-cn/-/releases/latest/download/" in mirror_cnb.README
    assert release_local.mirror("me/gm-releases", "me/gm-cn", dry_run=False) == 1  # 没有令牌不传
