"""发布用的脚本：试装增量包、固定的依赖版本。"""

import re
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
NEW = {"HaidouAssistant.nuspec": "0.2", "lib/app/HexAram.exe": "new", "lib/app/data/a.json": "same"}


@pytest.fixture
def check(tmp_path, monkeypatch, capsys):
    """在 releases 目录里放几个包，拼回来的结果是 rebuilt，返回（退出码，输出）。"""
    monkeypatch.syspath_prepend(str(ROOT / "packaging"))
    import check_delta

    def write(name, files):
        with zipfile.ZipFile(tmp_path / name, "w") as z:
            for path, text in files.items():
                z.writestr(path, text)

    def run(names, rebuilt=NEW):
        for old in tmp_path.glob("*.nupkg"):
            old.unlink()
        for name in names:
            write(name, NEW)
        monkeypatch.setattr(check_delta, "rebuild", lambda old, delta, out: write(out, rebuilt))
        return check_delta.main([str(tmp_path)]), capsys.readouterr().out

    return run


OLD_FULL, NEW_FULL, DELTA = "App-0.9.30-full.nupkg", "App-0.10.4-full.nupkg", "App-0.10.4-delta.nupkg"


def test_delta_that_rebuilds_the_full_package(check):
    code, out = check([NEW_FULL, DELTA, OLD_FULL])
    assert code == 0 and "可以用" in out and "3 个文件全部一致" in out


@pytest.mark.parametrize("rebuilt", [
    {**NEW, "lib/app/HexAram.exe": "old"},  # 内容不对
    {k: v for k, v in NEW.items() if "data" not in k},  # 少了
    {**NEW, "lib/app/data/gone.json": "x"},  # 旧文件没删掉
])
def test_delta_with_wrong_result(check, rebuilt):
    code, out = check([OLD_FULL, NEW_FULL, DELTA], rebuilt)
    assert code == 1 and "1 个文件不对" in out


def test_missing_delta(check):
    assert check([OLD_FULL, NEW_FULL])[0] == 1  # 有上一版却没有增量包
    assert check([OLD_FULL, "App-0.9.30-delta.nupkg", NEW_FULL])[0] == 1  # 是别的版本的
    assert check([NEW_FULL])[0] == 0  # 第一次发布，本来就没有


def test_download_links_match_the_software():
    """说明里写的国内下载地址，要和软件更新用的是同一个仓库。"""
    from hexaram.system.update_sources import CNB_REPO

    for name in ("README.md", "packaging/RELEASE_NOTES.md"):
        links = re.findall(r"https://cnb\.cool/[^/\s)]+/[^/\s)]+", (ROOT / name).read_text(encoding="utf-8"))
        assert links and set(links) == {f"https://cnb.cool/{CNB_REPO}"}, name


def test_updater_versions_match():
    """程序里的 velopack、打包用的 vpk 要是同一个版本，不然打出来的包可能更新不了。"""
    found = {
        name: re.search(pattern, (ROOT / name).read_text(encoding="utf-8")).group(1)
        for name, pattern in (
            ("pyproject.toml", r'"velopack==([\d.]+)"'),
            ("packaging/constraints.txt", r"(?m)^velopack==([\d.]+)$"),
            (".github/workflows/release.yml", r'VPK_VERSION: "([\d.]+)"'),
        )
    }
    assert len(set(found.values())) == 1, found
