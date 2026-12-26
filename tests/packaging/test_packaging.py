"""发布用的脚本：试装增量包、固定的依赖版本、云端和本机打包一不一样。"""

import re
import tomllib
import zipfile

import pytest

from grandmaster.system.update_sources import CHANNEL, package_version
from grandmaster.system.updater import PACK_ID
from tests.packaging.fakes import ROOT

NEW = {"Grandmaster.nuspec": "0.2", "lib/app/Grandmaster.exe": "new", "lib/app/data/a.json": "same"}


@pytest.fixture
def check(tmp_path, monkeypatch, capsys):
    """在 releases 目录里放几个包，拼回来的结果是 rebuilt，返回（退出码，输出）。"""
    monkeypatch.syspath_prepend(str(ROOT / "packaging"))
    import check_delta

    def write(name, files):
        with zipfile.ZipFile(tmp_path / name, "w") as z:
            for path, text in files.items():
                z.writestr(path, text)

    def run(names, rebuilt=NEW, before=NEW):
        for old in tmp_path.glob("*.nupkg"):
            old.unlink()
        for name in names:
            write(name, before if name == OLD_FULL else NEW)
        monkeypatch.setattr(check_delta, "rebuild", lambda old, delta, out: write(out, rebuilt))
        return check_delta.main([str(tmp_path)]), capsys.readouterr().out

    return run


OLD_FULL, NEW_FULL, DELTA = (f"App-{name}.nupkg" for name in ("0.9.30-windows-full", "0.10.4-windows-full", "0.10.4-windows-delta"))


def test_delta_that_rebuilds_the_full_package(check):
    code, out = check([NEW_FULL, DELTA, OLD_FULL])
    assert code == 0 and "可以用" in out and "3 个文件全部一致" in out


@pytest.mark.parametrize("rebuilt", [
    {**NEW, "lib/app/Grandmaster.exe": "old"},  # 内容不对
    {k: v for k, v in NEW.items() if "data" not in k},  # 少了
    {**NEW, "lib/app/data/gone.json": "x"},  # 旧文件没删掉
])
def test_delta_with_wrong_result(check, rebuilt):
    code, out = check([OLD_FULL, NEW_FULL, DELTA], rebuilt)
    assert code == 1 and "1 个文件不对" in out


def test_missing_delta(check):
    assert check([OLD_FULL, NEW_FULL])[0] == 1  # 有上一版却没有增量包
    assert check([OLD_FULL, "App-0.9.30-windows-delta.nupkg", NEW_FULL])[0] == 1  # 是别的版本的
    assert check([NEW_FULL])[0] == 0  # 第一次发布，本来就没有


def test_big_delta_says_which_files(check, monkeypatch):
    """依赖换了个装法，Qt 的 DLL 全挪了地方：增量包照样拼得起来，却从 0.6 MB 变成 13.9 MB，只有看数字才发现。"""
    import check_delta

    packages, before = [OLD_FULL, NEW_FULL, DELTA], {k: v for k, v in NEW.items() if "data" not in k}
    assert "::warning::" not in check(packages, before=before)[1]
    monkeypatch.setattr(check_delta, "USUAL", 0)
    code, out = check(packages, before=before)
    assert code == 0 and "::warning::" in out and "data/a.json" in out and "Grandmaster.exe" not in out


def test_download_links_match_the_software():
    """说明里写的国内下载地址，要和软件更新用的是同一个仓库。"""
    from grandmaster.system.update_sources import CNB_REPO

    for name in ("README.md", "packaging/RELEASE_NOTES.md"):
        links = re.findall(r"https://cnb\.cool/[^/\s)]+/[^/\s)]+", (ROOT / name).read_text(encoding="utf-8"))
        assert links and set(links) == {f"https://cnb.cool/{CNB_REPO}"}, name


@pytest.mark.parametrize("name, version", [
    (f"Grandmaster-0.30.29-{CHANNEL}-full.nupkg", "0.30.29"),
    (f"Grandmaster-0.31.30-trial.131-{CHANNEL}-delta.nupkg", "0.31.30-trial.131"),
    ("HaidouAssistant-0.29.29-full.nupkg", "0.29.29"),  # 改名以前的，没有频道
    ("HaidouAssistant-0.29.29-trial.66-delta.nupkg", "0.29.29-trial.66"),
])
def test_version_in_a_package_name(name, version):
    assert package_version(name) == version


def test_release_uses_the_channel_the_software_reads():
    """每条 vpk 命令都要写上频道，漏了就当成默认的 win：0.30 第一次发布就是上传时找不到包。"""
    workflow = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    assert re.search(rf"(?m)^  PACK_ID: {PACK_ID}$", workflow) and re.search(rf"(?m)^  CHANNEL: {CHANNEL}\b", workflow)
    commands = re.findall(r'(?m)^ *(?:vpk (?:download|upload)|\$pack = @\("pack").*$', workflow)
    assert len(commands) == 3
    assert not [c for c in commands if not re.search(r'--channel"?,? \$env:CHANNEL', c)]


def test_same_tools_everywhere():
    """程序里的 velopack、打包用的 vpk 要是同一个版本，不然打出来的包可能更新不了。本机打包用的也要和云端一样。"""
    def found(*places):
        return {name: re.search(pattern, (ROOT / name).read_text(encoding="utf-8")).group(1) for name, pattern in places}

    velopack = found(("pyproject.toml", r'"velopack==([\d.]+)"'), ("packaging/constraints.txt", r"(?m)^velopack==([\d.]+)$"),
                     (".github/workflows/release.yml", r'VPK_VERSION: "([\d.]+)"'), ("tools/mac_toolbox.py", r'"vpk\.([\d.]+)\.nupkg"'))
    python = found((".github/workflows/release.yml", r'python-version: "([\d.]+)"'), ("tools/mac_toolbox.py", r'"python\.(\d+\.\d+)\.\d+\.nupkg"'))
    assert len(set(velopack.values())) == 1 == len(set(python.values())), (velopack, python)


def test_every_dependency_is_pinned():
    """打包只装 constraints.txt 里写的。软件多用了一个包却没写进去，打出来的程序就会缺东西。"""
    def name(line):
        return re.sub(r"[-_.]+", "-", re.match(r"[\w.-]+", line)[0]).lower()

    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    extras = project["optional-dependencies"]
    pinned = {name(line) for line in (ROOT / "packaging/constraints.txt").read_text(encoding="utf-8").splitlines() if "==" in line and line[0] != "#"}
    assert {name(line) for line in project["dependencies"] + extras["gui"] + extras["winocr"]} <= pinned


def test_local_packages_are_made_like_the_released_ones(monkeypatch):
    """在 Mac 上打的包要和发布的一样，不然在本机试过也不算数。"""
    monkeypatch.syspath_prepend(str(ROOT / "tools"))
    from pack_mac import PACK

    workflow = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    listed = re.search(r'(?s)\$pack = @\((.*?)\)\n', workflow)[1].replace("$env:PACK_ID", f'"{PACK_ID}"').replace("$env:CHANNEL", f'"{CHANNEL}"')
    cloud = re.findall(r'"([^"]*)"|(\$version)', listed)
    cloud = " ".join(a or b for a, b in cloud).replace("\\", "/")
    for differs in ("-v $version ", "--releaseNotes dist/release_notes.md ", "-o releases "):  # 版本号、更新说明、放在哪，本来就不一样
        assert differs in cloud
        cloud = cloud.replace(differs, "")
    assert cloud == " ".join(PACK)
