"""把程序和数据放到一起（packaging/build_app.py）。不真的运行 PyInstaller，只看东西有没有放对。"""

from pathlib import Path

import pytest

from tests.packaging.fakes import ROOT


@pytest.fixture
def build(tmp_path, monkeypatch, capsys):
    """build(环境变量) 打一次包，返回（退出码，输出，运行过的脚本）。"""
    monkeypatch.syspath_prepend(str(ROOT / "packaging"))
    import build_app as b

    ran, dist = [], tmp_path / "dist"
    for name, value in (("ROOT", tmp_path), ("DIST", dist), ("APP", dist / "Grandmaster"), ("DATA", dist / "data"), ("NOTES", dist / "notes.md")):
        monkeypatch.setattr(b, name, value)
    (tmp_path / "README.md").write_text("说明", encoding="utf-8")

    def run(*args, quiet=False):
        name = next(Path(a).name for a in map(str, args[1:]) if a.endswith((".py", ".spec")))
        ran.append(name)
        if name == "grandmaster.spec":
            b.APP.mkdir(parents=True, exist_ok=True)
            (b.APP / "Grandmaster.exe").write_text("exe")
        elif name == "bundle_data.py":
            if args[2] == "坏的":
                raise b.BuildError("图标不完整")
            b.DATA.mkdir()
            (b.DATA / "latest.json").write_text("新数据", encoding="utf-8")
        return f"{name} 说的话\n"

    monkeypatch.setattr(b, "run", run)

    def go(**env):
        for name in ("DATA_REPO", "TFTSTATS_REPO", "PREVIOUS_DATA"):
            monkeypatch.delenv(f"GRANDMASTER_{name}", raising=False)
        for name, value in env.items():
            monkeypatch.setenv(f"GRANDMASTER_{name}", str(value))
        ran.clear()
        return b.main(), capsys.readouterr().out, sorted(ran)

    go.app = b.APP
    return go


def test_new_data_goes_into_the_app(build):
    code, out, ran = build(DATA_REPO="仓库")
    assert (code, ran) == (0, ["bundle_data.py", "bundle_tft.py", "grandmaster.spec"])
    assert "bundle_tft.py 说的话" in out  # 警告要打印出来，GitHub 才看得到
    assert {p.name for p in build.app.iterdir()} == {"Grandmaster.exe", "README.md", "data"}
    assert (build.app / "data" / "latest.json").read_text(encoding="utf-8") == "新数据"


def test_only_previous_data_is_copied_as_it_is(build, tmp_path):
    previous = tmp_path / "previous"
    previous.mkdir()
    (previous / "latest.json").write_text("旧数据", encoding="utf-8")
    assert build(PREVIOUS_DATA=previous)[::2] == (0, ["grandmaster.spec"])
    assert (build.app / "data" / "latest.json").read_text(encoding="utf-8") == "旧数据" and previous.exists()


def test_a_failed_half_fails_the_whole(build):
    code, out, _ = build(DATA_REPO="坏的")
    assert code == 1 and "图标不完整" in out


def test_only_ascii_names_in_the_package(build, tmp_path):
    """vpk 自带的 zstd 打不开中文名的文件，这种文件一变，增量包就断了。"""
    previous = tmp_path / "previous"
    previous.mkdir()
    (previous / "数据说明.txt").write_text("x")
    code, out, _ = build(PREVIOUS_DATA=previous)
    assert code == 1 and "数据说明.txt" in out
