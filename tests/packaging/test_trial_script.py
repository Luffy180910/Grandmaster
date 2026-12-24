"""tools/trial.sh：把一个分支合并进 trial 再推送。用本机的两个仓库。"""

import subprocess
import sys

import pytest

from tests.packaging.fakes import ROOT

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="在开发机上用的 bash 脚本")


@pytest.fixture
def clone(tmp_path):
    """clone() 是一个新的对话拉下来的仓库，返回在里面运行命令的函数。"""
    def run(cwd, *args, code=0):
        done = subprocess.run(args, cwd=cwd, capture_output=True, encoding="utf-8")
        assert done.returncode == code, done.stderr
        return done.stdout + done.stderr

    origin = tmp_path / "origin.git"
    run(tmp_path, "git", "init", "-q", "--bare", "-b", "main", str(origin))

    def make(name, *options):
        folder = tmp_path / name
        run(tmp_path, "git", "clone", "-q", *options, origin.as_uri(), str(folder))
        run(folder, "git", "config", "user.name", "t")
        run(folder, "git", "config", "user.email", "t@t")

        def do(*args, code=0):
            return run(folder, *args, code=code)

        def save(branch, file, text):
            do("git", "switch", "-q", "-c", branch, "origin/main")
            (folder / file).write_text(text, encoding="utf-8")
            do("git", "add", "-A")
            do("git", "commit", "-q", "-m", branch)

        do.save, do.folder = save, folder
        return do

    first = make("first")
    (first.folder / "a.txt").write_text("1\n2\n3\n", encoding="utf-8")
    first("git", "add", "-A")
    first("git", "commit", "-q", "-m", "开始")
    first("git", "push", "-q", "origin", "HEAD:main")
    yield make


def test_changes_from_several_chats_are_kept(clone):
    one, two = clone("one"), clone("two", "--single-branch")  # 第二个只拉了 main，也要看得到 trial
    script = str(ROOT / "tools" / "trial.sh")
    one.save("feat/one", "one.txt", "x")
    assert "已经推送到 trial" in one("bash", script)
    two.save("feat/two", "two.txt", "x")
    two("bash", script)
    one("git", "fetch", "-q")
    files = one("git", "ls-tree", "--name-only", "origin/trial").split()
    assert files == ["a.txt", "one.txt", "two.txt"]
    assert two("git", "branch", "--show-current").strip() == "feat/two"  # 手上的分支和文件不动
    assert not (two.folder / "one.txt").exists() and two("git", "worktree", "list").count("\n") == 1

    one.save("feat/three", "a.txt", "1\n三\n3\n")
    one("bash", script)
    two.save("feat/four", "a.txt", "1\n四\n3\n")
    before = one("git", "ls-remote", "origin", "trial")
    assert "有冲突：a.txt" in two("bash", script, code=1)
    assert one("git", "ls-remote", "origin", "trial") == before  # 有冲突就什么都不推


def test_needs_a_branch(clone):
    one = clone("one")
    one("git", "switch", "-q", "-c", "trial")
    assert "分支" in one("bash", str(ROOT / "tools" / "trial.sh"), code=1)
