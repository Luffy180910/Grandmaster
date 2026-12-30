"""在 Mac 上打 Windows 安装包，不用推送、不用等云端：第一次要下载工具，以后一次不到一分钟。

用法：python tools/pack_mac.py [--fresh-data]    工具放在哪、都有什么见 mac_toolbox.py

打包清单、依赖版本和步骤都和云端一样：打包、自检、做安装包、试装增量包。打好的在 dist/releases：

- Grandmaster-windows-Setup.exe     安装版，拷到 Windows 上装
- Grandmaster-windows-Portable.zip  免安装版

只给自己试；要发正式版用 release_mac.py，打包这几步是同一套。版本号是下一个「次」、最后一位写 0（0.31.29 之后是 0.32.0）：以后发了带新功能的
正式版，照样会自动更新过去；只换数据的（0.31.30）不会把它换掉。

数据默认用上一个正式版里的，不用下；``--fresh-data`` 重新下载两个模式的最新数据和图标，网顺的时候一共不到 3 分钟。
有两样在 Mac 上测不了，要到 Windows 上看：屏幕识别（Wine 里没有 Windows 的文字识别），窗口显示出来的样子（自检只画在内存里）。
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from mac_toolbox import ROOT, Download, PackError, Toolbox, fetch, fresh, read, unzip

sys.path.insert(0, str(ROOT / "src"))

from grandmaster.system.update_sources import CHANNEL, CNB_RELEASES, GITHUB_RELEASES, package_version  # noqa: E402
from grandmaster.version import version_key  # noqa: E402

DIST = ROOT / "dist"
APP = DIST / "Grandmaster"
RELEASES = DIST / "releases"
LOG = DIST / "pack.log"
STAMP = ROOT / "src" / "grandmaster" / "_build.py"
# 和 release.yml 里的一样，有测试看着
PACK = ("pack", "-u", "Grandmaster", "-p", "dist/Grandmaster", "-e", "Grandmaster.exe", "--channel", CHANNEL,
        "--packTitle", "Grandmaster", "--packAuthors", "Luffy180910", "-i", "packaging/app.ico", "--skip-updates")


def run(what: str, *args: object, env: dict[str, str], ok: tuple[int, ...] = (0,)) -> str:
    """做一步，说一声用了多久。它自己的输出放进 dist/pack.log，没成功才显示最后几行。"""
    started = time.monotonic()
    done = subprocess.run([str(a) for a in args], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          encoding="utf-8", errors="replace")
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"===== {what}\n{done.stdout}\n")
    if done.returncode not in ok:
        raise PackError(f"{what}没成功，全部输出在 {LOG}\n" + "\n".join(done.stdout.splitlines()[-25:]))
    print(f"{what}：{time.monotonic() - started:.0f} 秒", flush=True)
    return done.stdout


def last_release(folder: Path) -> Path:
    """上一个正式版的完整包：和它比着做增量包，数据也从里面拿。地址和软件更新用的一样，先国内再 GitHub。"""
    for source in (CNB_RELEASES, GITHUB_RELEASES):
        try:
            feed = json.loads(read(f"{source}/latest/download/releases.{CHANNEL}.json", tries=2).decode("utf-8-sig"))
        except PackError:
            continue
        full = next(a for a in feed["Assets"] if a["Type"] == "Full")
        urls = tuple(f"{s}/download/v{full['Version']}/{full['FileName']}" for s in (CNB_RELEASES, GITHUB_RELEASES))
        if not (folder / full["FileName"]).exists():
            print(f"下载上一个正式版 {full['Version']}（{full['Size'] / 1e6:.0f} MB）……", flush=True)
        package = fetch(Download(full["FileName"], urls, full["SHA256"].lower()), folder)
        for old in folder.glob("*-full.nupkg"):
            if old != package:
                old.unlink()
        return package
    have = sorted(folder.glob("*-full.nupkg"), key=lambda p: version_key(package_version(p.name)))
    if not have:
        raise PackError("国内和 GitHub 都连不上，拿不到上一个正式版")
    print(f"国内和 GitHub 都连不上，先用以前下好的 {package_version(have[-1].name)}", flush=True)
    return have[-1]


def data_of(package: Path) -> Path:
    """完整包里的 data 目录，解开过就直接用。"""
    folder = package.parent / f"data-{package_version(package.name)}"
    if not folder.exists():
        for old in package.parent.glob("data-*"):
            shutil.rmtree(old)
        with fresh(folder) as draft:
            unzip(package, draft, ("lib/app/data/",))
    return folder / "lib" / "app" / "data"


def next_version(released: str) -> str:
    """0.31.29 → 0.32.0。最后一位平时是数据的期数，写成 0 就比 0.31.x 都旧。"""
    major, minor = version_key(released)[:2]
    return f"{major}.{minor + 1}.0"


@contextmanager
def stamped(version: str, seq: int, built_at: int) -> Iterator[None]:
    """把版本号写进程序，云端也是写这个文件。打完删掉，不然从源码运行、跑测试也会以为自己是这个版本。"""
    STAMP.write_text(f'BUILD_VERSION = "{version}"\nDATA_SEQ = {seq}\nBUILT_AT = {built_at}\n', encoding="utf-8")
    try:
        yield
    finally:
        STAMP.unlink(missing_ok=True)


def download_data(folder: Path, env: dict[str, str]) -> dict[str, str]:
    """两个模式的最新数据，云端也是这样拿的。返回给 build_app.py 的环境变量。"""
    folder.mkdir(parents=True, exist_ok=True)
    found = {}
    for name, key, command in (("aramhex-data", "GRANDMASTER_DATA_REPO", ("bash", "tools/get_data.sh")),
                               ("tftstats-site", "GRANDMASTER_TFTSTATS_REPO",
                                ("git", "clone", "-q", "--depth", "1", "https://github.com/carsonhu/tftstats-site.git"))):
        target = folder / name
        for n in range(5):
            shutil.rmtree(target, ignore_errors=True)
            try:
                run(f"下载 {name}", *command, target, env=env)
                found[key] = str(target)
                break
            except PackError:
                if n == 4 and key == "GRANDMASTER_DATA_REPO":
                    raise
    return found


def selftest(env: dict[str, str]) -> None:
    """运行打好的程序，检查数据、图片、每一页和两个面板。"""
    out = DIST / "selftest.json"
    out.unlink(missing_ok=True)
    run("自检", "wine", "dist/Grandmaster/Grandmaster.exe", "--selftest", "dist/selftest.json", env=env, ok=(0, 1))
    checks = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {"error": "程序没有运行起来"}
    # 文字识别是 Windows 自带的，Wine 里没有，一定通不过
    if bad := {k: v for k, v in checks.items() if (not v or k == "error") and not k.startswith("winocr")}:
        raise PackError("自检没通过：\n" + "\n".join(f"{k}：{v}" for k, v in bad.items()))


def _match_previous_case(app_dir: Path, previous_pkg: Path) -> None:
    """对齐上一版完整包里的文件名大小写：Wine 下 PyInstaller 会把 vcruntime140.dll 写成大写，
    Windows 更新程序在大小写不敏感磁盘上打增量包时不会改名，导致拼回校验报文件不一致。
    """
    with zipfile.ZipFile(previous_pkg) as z:
        prev = {
            name.removeprefix("lib/app/").lower(): name.removeprefix("lib/app/")
            for name in z.namelist()
            if name.startswith("lib/app/") and not name.endswith("/")
        }
    for path in list(app_dir.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(app_dir).as_posix()
        want = prev.get(rel.lower())
        if want and want != rel:
            target = app_dir / want
            if path.parent == target.parent:
                tmp = path.with_name(path.name + ".case_tmp")
                path.rename(tmp)
                tmp.rename(target)


def build(env: dict[str, str], package: Path, version: str, seq: int, built_at: int, notes: str = "") -> None:
    """打包、自检、做安装包、试装增量包，云端也是这几步。notes 是发布说明的开头，正式发布（release_mac.py）才有。"""
    with stamped(version, seq, built_at):
        run("打包程序", sys.executable, "packaging/build_app.py", env=env)
    _match_previous_case(APP, package)
    shutil.rmtree(RELEASES, ignore_errors=True)
    RELEASES.mkdir()
    shutil.copy2(package, RELEASES)  # vpk 会和目录里的上一个版本比着做增量包
    extra: tuple[str, ...] = ()
    if notes:  # 和云端一样：这一版的变化，后面接上数据的说明
        data_notes = DIST / "data_notes.md"
        tail = data_notes.read_text(encoding="utf-8") if data_notes.exists() else ""
        (DIST / "release_notes.md").write_text(notes.rstrip("\n") + "\n" + tail, encoding="utf-8")
        extra = ("--releaseNotes", "dist/release_notes.md")
    with ThreadPoolExecutor(2) as pool:  # 两样都只读打好的程序，同时做
        jobs = [pool.submit(selftest, env),
                pool.submit(run, "做安装包", "vpk", *PACK, "-v", version, *extra, "-o", "dist/releases", env=env)]
        for job in jobs:
            job.result()
    print(run("试装增量包", sys.executable, "packaging/check_delta.py", RELEASES, env=env).strip())


def inputs(box: Toolbox, fresh_data: bool, aramkit_dir: Path | None = None) -> tuple[Path, dict[str, str], Path]:
    """（上一个正式版的完整包，打包用的环境变量，这次用的数据目录）。"""
    package = last_release(box.home / "releases")
    data = data_of(package)
    env = {**box.env(), "GRANDMASTER_PREVIOUS_DATA": str(data)}
    if aramkit_dir is not None:
        env["GRANDMASTER_ARAMKIT_DIR"] = str(aramkit_dir.expanduser().resolve())
    if fresh_data:
        env.update(download_data(box.home / "data", env))
    return package, env, Path(env["GRANDMASTER_DATA_REPO"]) if fresh_data else data


def pack(box: Toolbox, fresh_data: bool, aramkit_dir: Path | None = None) -> str:
    """返回打好的版本号。"""
    package, env, data = inputs(box, fresh_data, aramkit_dir=aramkit_dir)
    seq = json.loads((data / "latest.json").read_text(encoding="utf-8-sig"))["seq"]
    version = next_version(package_version(package.name))
    # 数据是照搬的就把打包时间写成 0：不知道是哪天下的，软件会自己去查有没有新的
    build(env, package, version, seq, int(time.time()) if fresh_data else 0)
    return version


def main() -> int:
    ap = argparse.ArgumentParser(description="在 Mac 上打 Windows 安装包")
    ap.add_argument("--fresh-data", action="store_true", help="重新下载最新的数据和图标，默认用上一个正式版里的")
    ap.add_argument("--aramkit", type=Path, help="本地 ARAMKit 数据目录（含 stats.zip、resources-zh-CN.zip）")
    args = ap.parse_args()
    if sys.platform != "darwin":
        print("这个只能在 Mac 上用。在 Windows 上打包运行 packaging\\build_windows.ps1")
        return 1
    if sys.version_info < (3, 11):  # Mac 自带的 python3 是 3.9
        print(f"要用 Python 3.11 以上，这个是 {sys.version.split()[0]}。先进入项目的虚拟环境")
        return 1
    started = time.monotonic()
    DIST.mkdir(exist_ok=True)
    LOG.unlink(missing_ok=True)
    box = Toolbox()
    try:
        with box.busy():
            box.prepare()
            version = pack(box, args.fresh_data or bool(args.aramkit), aramkit_dir=args.aramkit)
    except PackError as exc:
        print(exc)
        return 1
    print(f"\n打好了 {version}，一共 {time.monotonic() - started:.0f} 秒，在 {RELEASES}")
    for name, about in ((f"Grandmaster-{CHANNEL}-Setup.exe", "安装版"), (f"Grandmaster-{CHANNEL}-Portable.zip", "免安装版")):
        print(f"  {name}  {(RELEASES / name).stat().st_size / 1e6:.0f} MB  {about}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
