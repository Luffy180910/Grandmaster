"""版本号和更新说明自动生成（packaging/release_plan.py）。用临时的 git 仓库。"""

import re
import subprocess

import pytest

from tests.packaging.fakes import ROOT

TEMPLATE = "## Grandmaster\n\n### 这一版的变化\n<!-- 这一版的变化 -->\n\n0.20 的变化：手写的。\n\n### 功能\n"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """一个已经发布过 v0.20.29 的仓库。repo("git 参数", …) 运行 git，repo.save({文件: 内容}) 提交。"""
    monkeypatch.syspath_prepend(str(ROOT / "packaging"))
    import release_plan

    monkeypatch.setattr(release_plan, "ROOT", tmp_path)

    def git(*args):
        done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=tmp_path, capture_output=True, encoding="utf-8")
        assert done.returncode == 0, done.stderr
        return done.stdout

    def save(files):
        for path, text in files.items():
            (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / path).write_text(text, encoding="utf-8")
        git("add", "-A")
        git("commit", "-q", "-m", "改动")

    git("init", "-q", "-b", "main")
    save({"pyproject.toml": '[project]\nversion = "0.20.0"\n', "packaging/RELEASE_NOTES.md": TEMPLATE,
          "changes/README.md": "怎么写", "src/a.py": "1"})
    git("tag", "v0.20.29")
    git("tag", "v0.9.28")
    git("tag", "trial-build")
    git.save, git.plan = save, release_plan.make_plan
    return git


def test_nothing_new(repo):
    plan = repo.plan("release", 29)
    assert (plan.number, plan.build) == ("0.20", False)  # 已经发布过，不重复打包
    assert repo.plan("release", 29, forced=True).build  # 手动运行时照样打包
    plan = repo.plan("release", 30)  # 新一期数据：只换期数
    assert (plan.number, plan.build, plan.suffix) == ("0.20", True, "")
    assert "只更新了对局数据" in plan.notes and "手写的" in plan.notes


def test_new_notes_make_a_new_version(repo):
    repo.save({"changes/picker.md": "重随更准了\n- 出现过的不再算\n- 四选一也支持\n", "src/a.py": "2"})
    plan = repo.plan("release", 29, forced=True)
    assert (plan.number, plan.build) == ("0.21", True)
    assert "**重随更准了**\n- 出现过的不再算\n- 四选一也支持\n\n0.20 的变化" in plan.notes
    repo("tag", "v0.21.29")
    assert repo.plan("release", 29).build is False
    plan = repo.plan("release", 30)
    assert plan.number == "0.21" and "只更新了对局数据" in plan.notes and "0.21 的变化：重随更准了。" in plan.notes

    repo.save({"changes/picker.md": "重随更准了，改个错字"})  # 改旧的说明不算新的改动
    assert repo.plan("release", 29).build is False


def test_changes_wait_until_published_by_hand(repo, capsys):
    """有没发布的改动时，推送和每天的检查都不发，新一期数据也等着，不然会把它们带出去。手动运行才一起发。"""
    repo.save({"changes/icon.md": "换了图标"})
    repo.save({"changes/picker.md": "重随更准了"})
    for seq in (29, 30):
        plan = repo.plan("release", seq)
        assert (plan.number, plan.build, plan.held) == ("0.21", False, True)
    assert "gh workflow run" in capsys.readouterr().err
    plan = repo.plan("release", 30, forced=True)
    assert (plan.build, plan.held) == (True, False) and "**换了图标**\n\n**重随更准了**" in plan.notes

    repo("tag", "v0.21.30")  # 都发出去了，新数据又照常自动发
    assert repo.plan("release", 30).build is False and repo.plan("release", 31).build is True


def test_two_changes_at_once_do_not_collide(repo):
    """两个分支各写各的说明，一起合并就是一个版本；先后发布就是两个，后面的说明里只有自己的。"""
    for name in ("one", "two"):
        repo("switch", "-q", "-c", f"feat/{name}", "v0.20.29")
        repo.save({f"changes/{name}.md": f"改动 {name}"})
    repo("switch", "-q", "main")
    repo("merge", "-q", "--no-edit", "feat/one", "feat/two")
    plan = repo.plan("release", 29)
    assert plan.number == "0.21" and "**改动 one**\n\n**改动 two**" in plan.notes

    repo("reset", "-q", "--hard", "v0.20.29")
    repo("merge", "-q", "--no-ff", "--no-edit", "feat/one")
    repo("tag", "v0.21.29")
    repo("merge", "-q", "--no-edit", "feat/two")
    plan = repo.plan("release", 29)
    assert plan.number == "0.22" and "**改动 two**\n\n0.21 的变化：改动 one。" in plan.notes and "**改动 one**" not in plan.notes


def test_code_without_notes_is_pointed_out(repo, capsys):
    repo.save({"src/a.py": "2"})
    assert repo.plan("release", 29).build is False
    assert "没有新的说明" in capsys.readouterr().err


def test_bigger_version_is_set_by_hand(repo):
    repo.save({"pyproject.toml": '[project]\nversion = "1.0.0"\n'})
    assert repo.plan("release", 29).number == "1.0" and repo.plan("trial", 29, 5).number == "1.0"


def test_trial_version(repo):
    repo("switch", "-q", "-c", "trial")
    repo.save({"changes/picker.md": "重随更准了"})
    plan = repo.plan("trial", 29, 131)
    assert (plan.number, plan.suffix, plan.build, plan.follow) == ("0.21", "-trial.131", True, False)
    assert "给作者试新功能用的" in plan.notes and "**重随更准了**" in plan.notes and "手写的" not in plan.notes

    repo("switch", "-q", "main")
    repo.save({"changes/other.md": "别的改动"})
    repo("tag", "v0.21.29")
    repo("switch", "-q", "trial")
    with pytest.raises(RuntimeError, match="v0.21.29"):  # 缺了已经发布的改动，装上反而少了功能
        repo.plan("trial", 29, 132)
    repo("merge", "-q", "--no-edit", "main")
    assert repo.plan("trial", 29, 133).number == "0.22"


def test_when_trial_users_move_on(repo):
    """正式版里有了正在试的全部改动，试用的人才换过去；不然正在试的功能会突然不见。"""
    def follow():
        repo("update-ref", "refs/remotes/origin/trial", "trial")
        return repo.plan("release", 30).follow

    assert repo.plan("release", 30).follow  # 没有试用版
    repo("switch", "-q", "-c", "feat/picker")
    repo.save({"changes/picker.md": "重随更准了", "src/a.py": "2"})
    repo("switch", "-q", "-c", "trial", "main")
    repo("merge", "-q", "--no-ff", "--no-edit", "feat/picker")
    repo("switch", "-q", "main")
    assert not follow()
    repo.save({"changes/other.md": "别的改动"})
    assert not follow()
    repo("merge", "-q", "--no-ff", "--no-edit", "feat/picker")
    assert follow()

    repo("reset", "-q", "--hard", "v0.20.29")  # 正式发布时去掉了说明（使用者看不出变化），改动本身是有的
    repo("merge", "-q", "--no-ff", "--no-edit", "feat/picker")
    repo("rm", "-q", "changes/picker.md")
    repo.save({"src/b.py": "1"})
    assert follow()


@pytest.mark.parametrize("ref, event, kind, build", [
    ("refs/heads/main", "push", "release", "0"), ("refs/heads/main", "schedule", "release", "0"),
    ("refs/heads/main", "workflow_dispatch", "release", "1"),
    ("refs/heads/trial", "push", "trial", "1"), ("refs/heads/refactor/x", "push", "rehearsal", "1")])
def test_output_for_the_workflow(repo, monkeypatch, tmp_path, capsys, ref, event, kind, build):
    import io

    import release_plan

    repo.save({"changes/picker.md": "重随更准了\n- 细节"})
    out = tmp_path / "output"
    monkeypatch.setattr(release_plan.urllib.request, "urlopen", lambda url, timeout: io.BytesIO(b'\xef\xbb\xbf{"seq": 30}'))
    for name, value in (("GITHUB_REF", ref), ("GITHUB_RUN_NUMBER", "131"), ("GITHUB_EVENT_NAME", event), ("GITHUB_OUTPUT", str(out))):
        monkeypatch.setenv(name, value)
    assert release_plan.main([]) == 0
    text = out.read_text(encoding="utf-8")
    values = dict(line.split("=", 1) for line in text.split("notes<<")[0].splitlines())
    assert (values["kind"], values["build"], values["number"]) == (kind, build, "0.21")
    assert values["suffix"] == ("-trial.131" if kind == "trial" else "")
    end = re.search(r"notes<<(\w+)\n", text)[1]
    assert text.rstrip().endswith(f"\n{end}") and "**重随更准了**\n- 细节" in text
    capsys.readouterr()
    monkeypatch.delenv("GITHUB_EVENT_NAME")  # 在自己电脑上看
    assert release_plan.main(["--show"]) == 0 and "版本号 0.21.30，先攒着" in capsys.readouterr().out


def test_notes_in_this_repository():
    """仓库里真正的模板和说明文件写得对不对。"""
    template = (ROOT / "packaging" / "RELEASE_NOTES.md").read_text(encoding="utf-8")
    assert template.count("<!-- 这一版的变化 -->") == 1
    for path in (ROOT / "changes").glob("*.md"):
        assert path.name.isascii(), path
        if path.name != "README.md":
            title = path.read_text(encoding="utf-8").strip().splitlines()[0]
            assert not title.startswith(("#", "-", "*")) and not title.endswith("。") and not re.match(r"v?\d+\.\d+", title), path
