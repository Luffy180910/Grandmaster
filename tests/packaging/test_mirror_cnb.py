"""把新版本同步到国内（packaging/mirror_cnb.py）。用本机的假 GitHub 和假 CNB，规则照 CNB 接口文档。"""

import subprocess
import zipfile

import pytest

from grandmaster.system.update_sources import UpdateSource
from grandmaster.system.updater import AppUpdater
from tests.packaging.fakes import CNB_TOKEN, FEED, TRIAL_TAG, delta, full, github_release, names
from tests.system.test_updater import installed_app


def run(capsys, *args):
    import mirror_cnb

    code = mirror_cnb.main(list(args))
    out = capsys.readouterr().out
    assert CNB_TOKEN not in out
    return code, out


def test_first_sync(world, capsys):
    world.github = [github_release(v) for v in ("0.18.31", "0.18.30", "0.18.29")]
    code, out = run(capsys)
    assert code == 0 and "v0.18.31 已经同步到 CNB" in out
    latest = world.latest()
    assert latest["tag_name"] == "v0.18.31"
    assert names(latest) == sorted([FEED, "App-windows-Setup.exe", "App-windows-Portable.zip", full("0.18.31"),
                                    delta("0.18.31"), delta("0.18.30"), delta("0.18.29")])  # 旧版本只带增量包
    assert world.uploads[latest["id"], "App-windows-Setup.exe"] == world.github[0]["files"]["App-windows-Setup.exe"]
    assert world.log[-1][0] == "PATCH" and world.log[-1][2]["make_latest"] == "true"  # 都传好了才设为最新
    readme = subprocess.run(["git", "--git-dir", str(world.git), "show", "main:README.md"],
                            capture_output=True, encoding="utf-8").stdout
    assert "国内下载" in readme and "aramhex-data" in readme

    done = len(world.log)
    code, out = run(capsys)  # 再跑一次：什么都不做
    assert code == 0 and "不用同步" in out and len(world.log) == done


def test_software_sees_every_delta(world, capsys, tmp_path):
    """用真正的 Velopack 库从同步好的地址查：隔了两个版本，也是增量更新。"""
    world.github = [github_release(v) for v in ("0.18.31", "0.18.30", "0.18.29")]
    assert run(capsys)[0] == 0
    locator, app = installed_app(tmp_path, "0.18.29"), tmp_path / "app-0.18.29"
    with zipfile.ZipFile(app / "packages" / full("0.18.29"), "w") as z:  # 上次更新留下的完整包
        z.write(app / "current" / "sq.version", "App.nuspec")
    u = AppUpdater([UpdateSource("国内", world.web, lambda v: v.HttpSource(world.web + "/latest/download"), True)], locator)
    found = u.check()
    assert found.version == "0.18.31" and found.is_delta and found.notes == "0.18.31 的说明"
    assert [d.FileName for d in found.info.DeltasToTarget] == [delta("0.18.30"), delta("0.18.31")]


def test_versions_without_a_delta(world, capsys):
    """中间有一版没有增量包：再早的增量包接不上，不用带。版本号按数字比。"""
    world.github = [github_release("0.9.31"), github_release("0.10.33"), github_release("0.10.32", has_delta=False),
                    github_release("0.11.0", prerelease=True), {**github_release("0.12.0"), "tag_name": "test"}]
    assert run(capsys)[0] == 0
    assert world.latest()["tag_name"] == "v0.10.33"
    assert [n for n in names(world.latest()) if "nupkg" in n] == [delta("0.10.33"), full("0.10.33")]


def test_interrupted_sync_continues(world, capsys):
    """传到一半断了：使用者看到的还是上一个版本；下次运行接着传，传好的不重传。"""
    world.github = [github_release("0.18.30")]
    assert run(capsys)[0] == 0
    world.github.insert(0, github_release("0.18.31"))
    world.fail = lambda method, path: 500 if path.endswith("/tok/" + delta("0.18.31")) else None
    code, out = run(capsys)
    assert code == 1 and "::error::" in out and world.latest()["tag_name"] == "v0.18.30"
    world.fail = lambda method, path: None
    code, out = run(capsys)
    assert code == 0 and "App-windows-Setup.exe 上次已经传好" in out and world.latest()["tag_name"] == "v0.18.31"


def test_first_version_after_the_rename(world, capsys):
    """最新的还是改名以前的（清单叫 releases.win.json）：不用同步，也不算失败。新名字的发布以后，只传它自己的文件。"""
    old = github_release("0.29.29")
    old["files"]["releases.win.json"] = old["files"].pop(FEED)
    world.github = [old]
    code, out = run(capsys)
    assert code == 0 and "改名以前" in out and not world.cnb
    world.github.insert(0, github_release("0.30.29", has_delta=False))
    assert run(capsys)[0] == 0
    assert names(world.latest()) == sorted([FEED, "App-windows-Setup.exe", "App-windows-Portable.zip", full("0.30.29")])


def test_release_without_a_feed_is_an_error(world, capsys):
    broken = github_release("0.30.29")
    del broken["files"][FEED]
    world.github = [broken]
    code, out = run(capsys)
    assert code == 1 and "没有完整包" in out and not world.cnb


def test_home_page_follows_the_file_names(world, capsys, monkeypatch):
    """安装包改了名，仓库首页的下载链接也要换，不然点了是 404。新版本能下了才换，没换成不影响更新。"""
    import mirror_cnb

    def home():
        return subprocess.run(["git", "--git-dir", str(world.git), "show", "main:README.md"],
                              capture_output=True, encoding="utf-8").stdout

    for v in ("0.18.29", "0.18.30"):
        world.github.insert(0, github_release(v))
        code, out = run(capsys)
        assert code == 0 and "::warning::" not in out  # 第二次内容没变，不用再提交
    monkeypatch.setattr(mirror_cnb, "README", "新名字的下载链接\n")
    world.github.insert(0, github_release("0.18.31"))
    world.fail = lambda method, path: 500 if method == "PATCH" else None
    assert run(capsys)[0] == 1 and "国内下载" in home()
    world.fail = lambda method, path: None
    assert run(capsys)[0] == 0 and home() == "新名字的下载链接\n"


def test_short_outage_is_retried(world, capsys):
    world.github = [github_release("0.18.31")]
    left = [2]

    def flaky(method, path):
        if method == "PATCH" and left[0]:
            left[0] -= 1
            return 502

    world.fail = flaky
    code, out = run(capsys)
    assert code == 0 and "HTTP 502" in out and world.latest() is not None


def test_token_problems(world, capsys, monkeypatch):
    world.github = [github_release("0.18.31")]
    monkeypatch.setenv("CNB_TOKEN", "")
    code, out = run(capsys)
    assert code == 0 and "没有设置 CNB_TOKEN" in out  # 还没配置：提醒一下，不算失败
    code, out = run(capsys, "--dry-run")
    assert code == 0 and "要同步 v0.18.31：4 个文件" in out and not world.cnb
    monkeypatch.setenv("CNB_TOKEN", "expired")
    code, out = run(capsys)
    assert code == 1 and "过期" in out and not world.cnb


def test_missing_repository(world, capsys, monkeypatch, tmp_path):
    import mirror_cnb

    world.github = [github_release("0.18.31")]
    monkeypatch.setattr(mirror_cnb, "CNB_GIT", str(tmp_path / "nothing.git"))
    code, out = run(capsys)
    assert code == 1 and "还没建" in out and not world.cnb


def test_old_versions_are_removed_from_cnb(world, capsys):
    for seq in range(20, 30):
        world.github = [github_release(f"0.18.{n}") for n in range(seq, 19, -1)]
        assert run(capsys)[0] == 0
    assert sorted(r["tag_name"] for r in world.cnb.values()) == [f"v0.18.{n}" for n in range(25, 30)]
    assert world.latest()["tag_name"] == "v0.18.29"
    world.github = [github_release("0.18.30"), *world.github]
    world.fail = lambda method, path: 500 if method == "DELETE" else None
    code, out = run(capsys)
    assert code == 0 and "::warning::" in out  # 旧版本没删掉不影响同步


def test_token_is_only_sent_to_cnb(world):
    import mirror_cnb

    with pytest.raises(mirror_cnb.MirrorError):
        mirror_cnb.Cnb(CNB_TOKEN).call("POST", "https://example.com/steal")


# ---------------------------------------------------------------------- 试用版
def with_trial(world, v="0.19.31-trial.7"):
    """GitHub 上有一个正式版和一个试用版。"""
    trial = github_release(v)
    files = {n: c for n, c in trial["files"].items() if n in (full(v), delta(v), FEED)}
    world.github = [{**trial, "tag_name": TRIAL_TAG, "prerelease": True, "files": files}, github_release("0.18.31")]


def test_trial_is_copied_next_to_the_stable_version(world, capsys):
    with_trial(world)
    code, out = run(capsys)
    assert code == 0 and "v0.18.31 已经同步" in out and "试用版 0.19.31-trial.7 已经同步" in out
    trial = world.cnb_release(TRIAL_TAG)
    assert names(trial) == sorted([FEED, full("0.19.31-trial.7"), delta("0.19.31-trial.7")]) and trial["prerelease"]
    assert world.latest()["tag_name"] == "v0.18.31"  # 所有人看到的还是正式版
    done = len(world.log)
    code, out = run(capsys)
    assert code == 0 and "试用版已经是 0.19.31-trial.7" in out and len(world.log) == done

    with_trial(world, "0.19.31-trial.9")  # 又来一个：换上新的，旧的完整包删掉
    assert run(capsys)[0] == 0
    assert names(world.cnb_release(TRIAL_TAG)) == sorted([FEED, full("0.19.31-trial.9"), delta("0.19.31-trial.9")])


def test_trial_never_becomes_the_latest_version(world, capsys):
    """万一 CNB 把试用版当成了最新版本：清单还没放上去就停下，把正式版改回来，并且报错。"""
    with_trial(world)
    world.trial_becomes_latest = True
    code, out = run(capsys)
    assert code == 1 and "已经改回 v0.18.31" in out
    assert world.latest()["tag_name"] == "v0.18.31" and FEED not in names(world.cnb_release(TRIAL_TAG))


def test_trial_does_not_block_the_stable_version(world, capsys):
    """一个没同步成，另一个照样同步。"""
    with_trial(world)
    world.fail = lambda method, path: 500 if "trial" in path else None
    code, out = run(capsys)
    assert code == 1 and "试用版没有同步到国内" in out and world.latest()["tag_name"] == "v0.18.31"


def test_old_repository_gets_a_copy_too(world, capsys, monkeypatch):
    """改名前的旧仓库也同步一份，同步完地址换回新仓库。"""
    import mirror_cnb

    seen = []
    monkeypatch.setattr(mirror_cnb, "OLD_TARGETS", (("old/repo", "https://old.example/-/releases", "old.git"),))
    for name in ("mirror", "mirror_trial"):
        monkeypatch.setattr(mirror_cnb, name, lambda token, dry_run, n=name: seen.append((n, mirror_cnb.CNB_REPO,
                                                                                          mirror_cnb.CNB_GIT)) or "好了")
    new = (mirror_cnb.CNB_REPO, mirror_cnb.CNB_RELEASES, mirror_cnb.CNB_GIT)
    code, out = run(capsys)
    assert code == 0 and "old/repo：好了" in out
    assert [r for _, r, _ in seen] == [new[0], new[0], "old/repo", "old/repo"] and seen[2][2] == "old.git"
    assert (mirror_cnb.CNB_REPO, mirror_cnb.CNB_RELEASES, mirror_cnb.CNB_GIT) == new
