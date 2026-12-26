"""试用版怎么接起来（packaging/trial_line.py）：用真正的 Velopack 库看，一路都要是增量更新。"""

import json
import shutil
import zipfile
from types import SimpleNamespace

import pytest

from grandmaster.system.update_sources import UpdateSource
from grandmaster.system.updater import AppUpdater
from tests.packaging.fakes import FEED, TRIAL_TAG, delta, feed_entry, full, github_release
from tests.system.test_updater import MANIFEST, installed_app

STABLE, T1, T2, NEXT, T3 = "0.20.29", "0.21.29-trial.5", "0.21.30-trial.12", "0.21.30", "0.22.30-trial.20"


def package(path, version):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("App.nuspec", MANIFEST.format(version=version))


def pack(folder, version, has_delta=True):
    """vpk 打包以后目录里的样子：多了这个版本的包，清单里目录里的都有。"""
    package(folder / full(version), version)
    if has_delta:
        (folder / delta(version)).write_bytes(f"delta to {version}".encode() * 20)
    found = [(p.name.removeprefix("App-").partition("-windows-")[0], p) for p in folder.glob("*.nupkg")]
    entries = [feed_entry(v, p.name, p.read_bytes()) for v, p in found]
    (folder / FEED).write_text(json.dumps({"Assets": entries}), encoding="utf-8")


@pytest.fixture
def line(world, tmp_path, monkeypatch, capsys):
    """line(命令, 参数…) 运行脚本，返回（退出码，输出）。line.fresh() 是新机器上的 releases 目录，已经下好最新的正式版。"""
    import check_delta
    import trial_line

    def vpk(args, **_kwargs):
        assert args[:3] == ["vpk", "delta", "generate"]
        line.generated = [args[i + 1].replace("\\", "/").rsplit("/", 1)[1] for i, a in enumerate(args) if a in ("--base", "--new")]
        with open(args[args.index("--output") + 1], "wb") as f:
            f.write(b"special delta" * 9)

    monkeypatch.setattr(trial_line, "subprocess", SimpleNamespace(run=vpk, SubprocessError=RuntimeError))
    monkeypatch.setattr(check_delta, "rebuild", lambda old, delta, out: shutil.copy(line.new, out))
    world.github = [github_release(STABLE)]
    package(tmp_path / "stable.nupkg", STABLE)
    world.github[0]["files"][full(STABLE)] = (tmp_path / "stable.nupkg").read_bytes()

    def line(*args):
        code = trial_line.main([str(a) for a in args])
        return code, capsys.readouterr().out

    def fresh(stable=STABLE):
        folder = tmp_path / f"releases-{len(list(tmp_path.glob('releases-*')))}"
        folder.mkdir()
        package(folder / full(stable), stable)
        return folder

    def trial(version):
        folder = fresh()
        assert line("previous", folder)[0] == 0
        pack(folder, version)
        notes = tmp_path / "notes.md"
        notes.write_text("这次试什么", encoding="utf-8")
        assert line("publish", folder, version, notes)[0] == 0
        return folder

    line.fresh, line.trial, line.new = fresh, trial, None
    yield line


def asks(world, tmp_path, installed):
    """装着这个版本、打开了开关的人能查到什么：（版本，要下的增量包）。"""
    root = tmp_path / f"app-{installed}"
    if root.exists():
        shutil.rmtree(root)
    locator = installed_app(tmp_path, installed)
    package(root / "packages" / full(installed), installed)
    url = f"{world.github_web}/download/{TRIAL_TAG}"
    found = AppUpdater([UpdateSource("试用版", world.github_web, lambda v: v.HttpSource(url), trial=True)], locator).check()
    return found and (found.version, [d.FileName for d in found.info.DeltasToTarget])


def test_trials_follow_each_other(world, line, tmp_path):
    line.trial(T1)
    release = world.github_release(TRIAL_TAG)
    assert release["prerelease"] and release["body"] == "这次试什么" and T1 in release["name"]
    assert sorted(release["files"]) == sorted([FEED, full(T1), delta(T1)])
    assert asks(world, tmp_path, STABLE) == (T1, [delta(T1)])

    folder = line.trial(T2)
    assert (folder / full(T1)).exists()  # 和上一个试用版比着做，不是和正式版
    assert world.trial_feed() == [(T2, "Full"), (T2, "Delta"), (T1, "Delta")]
    assert sorted(release["files"]) == sorted([FEED, full(T2), delta(T2), delta(T1)])  # 旧的完整包不留
    assert asks(world, tmp_path, T1) == (T2, [delta(T2)])
    assert asks(world, tmp_path, STABLE) == (T2, [delta(T1), delta(T2)])
    assert asks(world, tmp_path, T2) is None


def test_released_changes_join_the_line(world, line, tmp_path):
    """试过的改动正式发布了：试用的人也是增量更新过去，下一个试用版再接在它后面。"""
    line.trial(T1)
    line.trial(T2)
    folder = line.fresh()
    pack(folder, NEXT)
    line.new = folder / full(NEXT)
    code, out = line("follow", folder, NEXT, "--dry-run")  # 演练：做出来试装一遍，不上传
    assert code == 0 and "可以接在" in out and world.trial_feed()[0] == (T2, "Full")
    code, out = line("follow", folder, NEXT)
    assert code == 0 and "文件全部一致" in out and line.generated == [full(T2), full(NEXT)]
    assert world.trial_feed() == [(NEXT, "Full"), (NEXT, "Delta"), (T2, "Delta"), (T1, "Delta")]
    assert world.github_release(TRIAL_TAG)["files"][delta(NEXT)].startswith(b"special")  # 不是给正式版用的那个增量包
    assert asks(world, tmp_path, T2) == (NEXT, [delta(NEXT)])

    folder = line.fresh(NEXT)
    code, out = line("previous", folder)
    assert "最新的正式版" in out
    pack(folder, T3)
    assert line("publish", folder, T3)[0] == 0
    assert asks(world, tmp_path, NEXT) == (T3, [delta(T3)])
    assert asks(world, tmp_path, T2) == (T3, [delta(NEXT), delta(T3)])


def test_stable_release_in_between_does_not_break_the_line(world, line, tmp_path):
    """正在试甲，别的对话先发布了乙：试用的人还装着原来的试用版，下一个试用版要接着它做，不是接着新的正式版。"""
    line.trial(T1)
    folder = line.fresh(NEXT)
    assert T1 in line("previous", folder)[1] and [p.name for p in folder.iterdir()] == [full(T1)]
    pack(folder, T3)
    assert line("publish", folder, T3)[0] == 0
    assert asks(world, tmp_path, T1) == (T3, [delta(T3)])


def test_line_starts_over_from_a_newer_stable_version(world, line, tmp_path):
    """试过的都发布了，之后又发过只换数据的正式版：试用的人跟着正式版走，下一个试用版接着最新的正式版做，旧的增量包不要了。"""
    line.trial(T1)
    folder = line.fresh()
    pack(folder, NEXT)
    line.new = folder / full(NEXT)
    assert line("follow", folder, NEXT)[0] == 0
    folder = line.fresh("0.21.31")
    assert "最新的正式版" in line("previous", folder)[1]
    pack(folder, T3)
    assert line("publish", folder, T3)[0] == 0
    assert world.trial_feed() == [(T3, "Full"), (T3, "Delta")]
    assert asks(world, tmp_path, "0.21.31") == (T3, [delta(T3)])


def test_without_a_delta_the_old_ones_are_useless(world, line):
    line.trial(T1)
    folder = line.fresh()
    line("previous", folder)
    pack(folder, T2, has_delta=False)
    assert line("publish", folder, T2)[0] == 0
    assert world.trial_feed() == [(T2, "Full")]


def test_nothing_to_follow(world, line):
    folder = line.fresh()
    pack(folder, "0.20.30")
    assert "没有正在用的试用版" in line("follow", folder, "0.20.30")[1]
    line.trial(T2)
    code, out = line("follow", folder, "0.20.30")  # 只换数据的正式版，比试用版旧
    assert code == 0 and "先不接" in out and world.trial_feed()[0] == (T2, "Full")


def test_older_trial_cannot_replace_a_newer_one(world, line):
    folder = line.trial(T2)
    pack(folder, T1)
    code, out = line("publish", folder, T1)
    assert code == 1 and "已经有更新的试用版" in out and world.trial_feed()[0] == (T2, "Full")


def test_interrupted_upload_is_retried(world, line):
    """传到一半断了会留下坏的同名文件：删掉重传。清单最后才换，所以一直都是好的。"""
    line.trial(T1)
    left = [2]

    def flaky(method, name):
        if method == "upload" and name == full(T2) and left[0]:
            left[0] -= 1
            world.github_release(TRIAL_TAG)["files"][name] = b"half"
            return 422

    world.fail = flaky
    folder = line.trial(T2)
    assert world.github_release(TRIAL_TAG)["files"][full(T2)] == (folder / full(T2)).read_bytes()
    posts = [p for m, p in world.github_log if m == "POST" and "name=" in p][-5:]
    assert posts[-1].endswith(FEED)
    world.fail = lambda method, name: 422 if name == full(T3) else None
    folder = line.fresh()
    line("previous", folder)
    pack(folder, T3)
    code, out = line("publish", folder, T3)
    assert code == 1 and "::error::" in out and world.trial_feed()[0] == (T2, "Full")
