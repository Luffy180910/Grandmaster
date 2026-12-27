"""tools/work.sh：几个对话各用各的文件夹，排着队合并进 main。用本机的两个仓库。"""

import os
import subprocess
import sys

import pytest

from tests.packaging.fakes import ROOT

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="在开发机上用的 bash 脚本")
SCRIPT = str(ROOT / "tools" / "work.sh")


class Chat:
    """一个对话：在自己的文件夹里改东西。"""

    def __init__(self, folder):
        self.folder = folder

    def git(self, *args):
        done = subprocess.run(["git", *args], cwd=self.folder, capture_output=True, encoding="utf-8")
        assert done.returncode == 0, done.stderr
        return done.stdout.strip()

    def work(self, *args, code=0, test="true"):
        env = {**os.environ, "WORK_TEST": test, "WORK_WAIT": "0", "PYTHON": ""}
        done = subprocess.run(["bash", SCRIPT, *args], cwd=self.folder, capture_output=True, encoding="utf-8", env=env)
        assert done.returncode == code, done.stdout + done.stderr
        return done.stdout + done.stderr

    def save(self, file, text):
        path = self.folder / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", f"改 {file}")

    def new(self, branch):
        self.work("new", branch)
        return Chat(self.folder.parent / f"{self.folder.name}-{branch.replace('/', '-')}")

    def main(self, *args):
        self.git("fetch", "-q")
        return self.git("log", "--format=%s", "origin/main", "--first-parent", *args).split("\n")


@pytest.fixture
def home(tmp_path):
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(tmp_path / "origin.git")], check=True)
    subprocess.run(["git", "clone", "-q", (tmp_path / "origin.git").as_uri(), str(tmp_path / "home")], check=True, capture_output=True)
    chat = Chat((tmp_path / "home").resolve())
    chat.git("config", "user.name", "t")
    chat.git("config", "user.email", "t@t")
    chat.save("a.txt", "1\n2\n3\n")
    chat.git("push", "-q", "origin", "HEAD:main")
    return chat


def test_each_chat_has_its_own_folder(home):
    one, two = home.new("feat/one"), home.new("feat/two")
    one.save("one.txt", "x")
    assert not (two.folder / "one.txt").exists() and not (home.folder / "one.txt").exists()
    assert one.git("branch", "--show-current") == "feat/one"
    assert "已经有 feat/one" in two.work("new", "feat/one", code=1)
    assert "分支名" in home.work("new", "one", code=1)


def test_list_shows_who_touches_the_same_files(home):
    assert "没有别的分支" in home.work("list")
    one, two, three = home.new("feat/one"), home.new("feat/two"), home.new("feat/three")
    one.save("a.txt", "一")
    (two.folder / "a.txt").write_text("二", encoding="utf-8")  # 还没提交的也算
    three.save("c.txt", "x")
    shown = home.work("list")
    assert "和 feat/two 都改了：a.txt" in shown and "和 feat/one 都改了：a.txt" in shown
    assert "（有没提交的改动）" in shown and "feat/three 都改了" not in shown
    one.work("land", "改了 a")
    assert "main 后来也改了：a.txt" in home.work("list")


def test_list_stays_short_when_many_files_moved(home):
    for name in ("feat/one", "feat/two"):
        folder = home.new(name).folder
        for n in range(8):
            (folder / f"{n}.txt").write_text(name, encoding="utf-8")
    assert "和 feat/two 都改了：0.txt、1.txt、2.txt、3.txt、4.txt 等 8 个" in home.work("list")


def test_tests_use_the_python_of_the_main_folder(home):
    """单独的文件夹里没有 .venv。"""
    python = home.folder / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text('#!/bin/bash\necho "跑了 $*"\n', encoding="utf-8")
    python.chmod(0o755)
    said = home.new("feat/one").work("test", "tests/ui", "-x")
    assert said.startswith("跑了 -m pytest") and said.endswith("tests/ui -x\n")


def test_lands_as_one_merge_with_what_was_tested(home):
    one = home.new("feat/one")
    one.save("one.txt", "x")
    assert "已经推送到 main" in one.work("land", "加了一个文件", "细节\n\n结尾", test="test -f one.txt")
    assert home.main("-1") == ["合并 feat/one：加了一个文件"]
    assert home.git("log", "-1", "--format=%b", "origin/main") == "细节\n\n结尾"
    assert "没有 main 还没有的提交" in one.work("land", "再来一次", code=1)


def test_nothing_is_pushed_when_something_is_wrong(home):
    one = home.new("feat/one")
    one.save("one.txt", "x")
    before = home.main()
    assert "测试没过" in one.work("land", "x", code=1, test="false")
    assert "一句话" in one.work("land", code=1)
    (one.folder / "forgot.txt").write_text("x", encoding="utf-8")
    assert "forgot.txt" in one.work("land", "x", code=1)  # 新文件忘了提交，本机测得过，别人那里会坏
    assert "改动所在的分支" in home.work("land", "x", code=1)
    assert home.main() == before


def test_tests_again_when_main_moved_meanwhile(home):
    """各自都测过、合到一起却坏了：别人先合并了，就要带着别人的改动再测一遍。"""
    one, two = home.new("feat/one"), home.new("feat/two")
    one.save("one.txt", "x")
    two.save("two.txt", "x")
    meanwhile = f"ls >> ../seen; test -f two.txt || (cd '{two.folder}' && WORK_TEST=true bash '{SCRIPT}' land 先合并)"
    assert "再测一遍" in one.work("land", "后合并", test=meanwhile)
    assert home.main("-2") == ["合并 feat/one：后合并", "合并 feat/two：先合并"]
    assert (home.folder.parent / "seen").read_text(encoding="utf-8").split() == ["a.txt", "one.txt", "a.txt", "one.txt", "two.txt"]


def test_conflicts_are_left_for_the_chat_to_solve(home):
    one, two = home.new("feat/one"), home.new("feat/two")
    one.save("a.txt", "1\n一\n3\n")
    two.save("a.txt", "1\n二\n3\n")
    one.work("land", "一")
    assert "有冲突：a.txt" in two.work("land", "二", code=1)
    two.save("a.txt", "1\n一二\n3\n")
    two.work("land", "二")
    assert home.git("show", "origin/main:a.txt") == "1\n一二\n3"


def test_updates_must_be_rehearsed_first(home):
    one = home.new("refactor/updater")
    one.save("src/grandmaster/system/updater.py", "x")
    assert "演练" in one.work("land", "x", code=1)
    one.work("land", "--rehearsed", "演练过了")
    two = home.new("feat/notes")
    two.save("packaging/RELEASE_NOTES.md", "x")
    two.work("land", "只改说明")
    three = home.new("feat/icons")
    three.save("packaging/bundle_data.py", "x")  # 坏了会在打包时当场失败，不用演练
    three.work("land", "多带一种图标")
    four = home.new("refactor/mirror")
    four.save("packaging/mirror_cnb.py", "x")
    assert "演练" in four.work("land", "x", code=1)


def test_only_prose_skips_the_tests(home):
    one = home.new("fix/words")
    one.save("docs/dev/ui.md", "x")
    one.save("changes/words.md", "x")
    assert "不跑测试" in one.work("land", "只改说明", test="false")
    two = home.new("fix/both")
    two.save("docs/dev/ui.md", "y")
    two.save("src/a.py", "x")
    assert "测试没过" in two.work("land", "也改了代码", code=1, test="false")


def test_a_published_note_cannot_be_used_again(home):
    """接着改以前发布过的说明，发布页上不会写：换成路飞的桌宠就这样漏过一次。"""
    home.save("changes/pet.md", "多了桌宠")
    home.git("tag", "v0.32.29")
    home.save("changes/bench.md", "还没发布的")
    home.git("rm", "-q", "changes/pet.md")
    home.git("commit", "-q", "-m", "删掉发布过的")
    home.git("push", "-q", "origin", "HEAD:main")
    one = home.new("feat/one")
    one.save("changes/bench.md", "还没发布的，改了几个字")
    one.work("land", "改说明")
    one.save("changes/pet.md", "换成路飞")
    assert "另起一个：changes/pet.md" in one.work("land", "换成路飞", code=1)


def test_done_only_removes_what_is_merged(home):
    one = home.new("feat/one")
    one.save("one.txt", "x")
    one.git("push", "-q", "origin", "feat/one")
    assert "没合并到 main" in home.work("done", "feat/one", code=1)
    one.work("land", "一")
    (one.folder / "later.txt").write_text("x", encoding="utf-8")
    assert "没提交" in home.work("done", "feat/one", code=1)
    (one.folder / "later.txt").unlink()
    assert "删掉了 feat/one" in one.work("done", "feat/one")
    assert not one.folder.exists() and home.git("branch", "-a").count("feat/one") == 0
    for name in ("main", "trial"):
        assert "不能删" in home.work("done", name, code=1)
