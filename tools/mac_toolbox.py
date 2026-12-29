"""在 Mac 上打 Windows 包要用的工具，给 ``pack_mac.py`` 用。

PyInstaller 只能打它所在系统的包，所以要有一份 Windows 版的 Python，用 Wine 运行：Wine 让 Mac 直接运行 Windows 程序，
不用装虚拟机。做安装包的 vpk 有 Mac 能用的，直接运行，比在 Wine 里快。

第一次用时下载，解开以后约 1.5 GB，放在 ``~/Library/Caches/grandmaster-pack``，几个工作目录共用。不往系统里装东西，
整个文件夹删掉就没了，下次会重新下。每个文件都核对校验值，断了接着下。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
HOME = Path(os.environ.get("GRANDMASTER_PACK_HOME") or "~/Library/Caches/grandmaster-pack").expanduser()
TRIES = 60  # 国内连这些站点经常断，每次接着下，多试几回
STUB = "icuuc.dll"  # Qt 要用、Wine 里没有的系统文件


@dataclass(frozen=True)
class Download:
    name: str
    urls: tuple[str, ...]  # 先用前面的，下不动再换
    digest: str  # sha256 或 sha512


NUGET = "https://api.nuget.org/v3-flatcontainer"
# 版本要和云端一样：Python 是 release.yml 里的 3.12，vpk 是那里的 VPK_VERSION
PYTHON = Download("python.3.12.10.nupkg", (f"{NUGET}/python/3.12.10/python.3.12.10.nupkg",),
                  "bbda4dcf688a94211b62d50968a91b38f305d0b8d1ecd90269f74a86f8a0a4fcebb7ca162a0753a47691eb3df0c964009bd3d8194c6fd19afae8d5fd01e1cc0f")
VPK = Download("vpk.1.2.161.nupkg", (f"{NUGET}/vpk/1.2.161/vpk.1.2.161.nupkg",),
               "359f48f056f0973e1b1cf971bd67862b1dd35c21147f801d3c78541e2769a6033708a56dd5b1801c7add0630a36344b5ba892997ad2f03cf3dc00ccedbf8b19b")
DOTNET = Download("dotnet-runtime-10.0.16-osx-arm64.tar.gz",
                  ("https://builds.dotnet.microsoft.com/dotnet/Runtime/10.0.16/dotnet-runtime-10.0.16-osx-arm64.tar.gz",),
                  "33373e33c543962c02936761c1f5f0fa766896b503f878bc4b6bcb153175f1595e2788c40a9c8592bfc338cfc13080189668cc9b97dba396d8370dee1ba727f7")
WINE = Download("wine-stable-11.0_1-macos-x64.tar.xz",
                ("https://github.com/Gcenx/macOS_Wine_builds/releases/download/11.0_1/wine-stable-11.0_1-macos-x64.tar.xz",),
                "b50dc50ec7f41d58b115a6b685d4d1315ba3c797bd3aa0f49213f2703cb82388")


class PackError(RuntimeError):
    pass


# ---------------------------------------------------------------------- 下载
def read(url: str, tries: int = TRIES // 2) -> bytes:
    """读一个小文件，例如清单。"""
    for n in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Grandmaster"}), timeout=15) as resp:
                return resp.read()
        except OSError as exc:  # HTTPError 也是
            if n == tries - 1:
                raise PackError(f"连不上 {url}：{exc}") from exc
            time.sleep(min(n, 5))
    raise AssertionError


def digest(path: Path, want: str) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256" if len(want) == 64 else "sha512").hexdigest()


def fetch(item: Download, folder: Path, tries: int = TRIES) -> Path:
    """下载一个文件。下好的不再下，断了接着下，校验值不对就从头来。"""
    target, part = folder / item.name, folder / f"{item.name}.part"
    if target.exists():
        return target
    folder.mkdir(parents=True, exist_ok=True)
    urls, said = item.urls, ""
    for n in range(tries):
        had = part.stat().st_size if part.exists() else 0
        done = subprocess.run(
            ["curl", "-fsSL", "-C", "-", "--connect-timeout", "15", "--speed-limit", "2000", "--speed-time", "30",
             "-w", "%{http_code}", "-o", str(part), urls[0]], capture_output=True, encoding="utf-8")
        if part.exists() and digest(part, item.digest) == item.digest:
            return part.rename(target)
        if done.returncode == 0 or done.stdout == "416":  # 下完了却不对，或者比人家的还长
            part.unlink(missing_ok=True)
            urls, said = urls[1:] or urls, "内容和校验值对不上"  # 给的东西不对，还有别的地址就不再用它
        else:
            said = done.stderr.strip() or said
            if not part.exists() or part.stat().st_size == had:  # 一点都没下到，换一个试。下得动就一直用它，免得两边的拼在一起
                urls = urls[1:] + urls[:1]
        time.sleep(min(n, 5))
    raise PackError(f"{item.name} 下不来：{said}。再运行一次会接着下")


def fetch_all(items: list[Download], folder: Path) -> list[Path]:
    todo = [i for i in items if not (folder / i.name).exists()]
    if todo:
        print(f"第一次用，或者依赖换了版本：要下载 {len(todo)} 个文件，放在 {HOME}", flush=True)
    with ThreadPoolExecutor(4) as pool:
        jobs = [pool.submit(fetch, item, folder) for item in items]
        while wait(jobs, timeout=20).not_done:
            size = sum(p.stat().st_size for i in todo for p in folder.glob(f"{i.name}*"))
            print(f"  已经下了 {size / 1e6:.0f} MB，还剩 {sum(not j.done() for j in jobs)} 个文件", flush=True)
        return [job.result() for job in jobs]


def fit(name: str) -> int:
    """这个安装文件给 Windows 上的 Python 3.12 用合不合适，数字小的优先，0 是用不了。"""
    abi3 = re.search(r"-cp3(\d+)-abi3-win_amd64\.whl$", name)
    if name.endswith("-cp312-cp312-win_amd64.whl"):
        return 1
    if abi3:
        return 2 if int(abi3[1]) <= 12 else 0
    return 3 if name.endswith("-none-win_amd64.whl") else 4 if name.endswith("-none-any.whl") else 0


def wheel(pin: str, folder: Path) -> Download:
    """constraints.txt 里的一行 → 要下载的文件。支持 PyPI 的 ``==``，也支持直链 ``name @ url  # sha256=...``。"""
    if " @ " in pin:
        raw_url, _, comment = pin.partition(" @ ")[2].partition("#")
        url = raw_url.strip()
        sha = comment.split("sha256=")[1].strip().split()[0] if "sha256=" in comment else ""
        if not sha:
            raise PackError(f"{pin} 缺少 sha256 校验值")
        return Download(url.rsplit("/", 1)[-1], (url,), sha)
    name, _, version = pin.partition("==")
    asked = folder / f"{pin}.json"  # 问到的先记下来，中途断了下次不用重新问
    if not asked.exists():
        asked.write_bytes(read(f"https://pypi.org/pypi/{name}/{quote(version)}/json"))
    files = json.loads(asked.read_bytes())["urls"]
    best = min((f for f in files if fit(f["filename"])), key=lambda f: fit(f["filename"]), default=None)
    if best is None:
        raise PackError(f"{pin} 没有给 Windows 用的安装文件")
    mirror = best["url"].replace("https://files.pythonhosted.org/", "https://mirrors.aliyun.com/pypi/")
    return Download(best["filename"], (mirror, best["url"]), best["digests"]["sha256"])


def pins() -> list[str]:
    lines = (ROOT / "packaging" / "constraints.txt").read_text(encoding="utf-8").splitlines()
    return [line.strip() for line in lines if ("==" in line or " @ " in line) and not line.startswith("#")]


# ---------------------------------------------------------------------- 解开、安装
@contextmanager
def fresh(folder: Path) -> Iterator[Path]:
    """先放进旁边的临时文件夹，都好了再改名，中途断了不会留下半个。"""
    draft = folder.with_name(f"{folder.name}.new")
    shutil.rmtree(draft, ignore_errors=True)
    draft.mkdir(parents=True)
    yield draft
    shutil.rmtree(folder, ignore_errors=True)
    draft.rename(folder)


def unzip(archive: Path, folder: Path, only: tuple[str, ...] = ("",)) -> None:
    with zipfile.ZipFile(archive) as z:
        z.extractall(folder, [n for n in z.namelist() if n.startswith(only)])


def stub_dll(name: str, exports: list[str]) -> bytes:
    """一个最小的 64 位 DLL：导出这些名字，每个都只返回 0。

    Qt 6.12 读文字编码要用 Windows 10 自带的 icuuc.dll，Wine 里没有，少了它 Qt 根本加载不了。软件只用 UTF-8，走不到里面。
    """
    exports = sorted(exports)  # 加载程序按名字二分查找，要排好序
    n, text_at, data_at = len(exports), 0x1000, 0x2000
    text = b"\x31\xc0\xc3".ljust(16, b"\xcc") * n  # xor eax, eax; ret
    ords = data_at + 40 + 8 * n
    strings, where = b"", []
    for s in (name, *exports):
        where.append(ords + 2 * n + len(strings))
        strings += s.encode() + b"\0"
    data = struct.pack("<IIHHIIIIIII", 0, 0, 0, 0, where[0], 1, n, n, data_at + 40, data_at + 40 + 4 * n, ords)
    data += struct.pack(f"<{n}I", *(text_at + 16 * i for i in range(n))) + struct.pack(f"<{n}I", *where[1:])
    data += struct.pack(f"<{n}H", *range(n)) + strings
    sizes = [len(text), len(data)]
    text, data = (b + b"\0" * (-len(b) % 0x200) for b in (text, data))
    head = b"MZ".ljust(60, b"\0") + struct.pack("<I", 64) + b"PE\0\0"
    head += struct.pack("<HHIIIHH", 0x8664, 2, 0, 0, 0, 240, 0x2022)
    head += struct.pack("<HBBIIIIIQIIHHHHHHIIIIHHQQQQII", 0x20B, 14, 0, len(text), len(data), 0, 0, text_at, 0x180000000, 0x1000, 0x200,
                        6, 0, 0, 0, 6, 0, 0, 0x3000, 0x400, 0, 2, 0x160, 0x100000, 0x1000, 0x100000, 0x1000, 0, 16)
    head += struct.pack("<II", data_at, sizes[1]) + b"\0" * 8 * 15
    for label, size, at, raw, start, flags in ((b".text", sizes[0], text_at, len(text), 0x400, 0x60000020),
                                               (b".rdata", sizes[1], data_at, len(data), 0x400 + len(text), 0x40000040)):
        head += struct.pack("<8sIIIIIIHHI", label, size, at, raw, start, 0, 0, 0, 0, flags)
    return head.ljust(0x400, b"\0") + text + data


def imported_from(library: Path, dll: str, site: Path) -> list[str]:
    """library 从 dll 里用了哪些名字。pefile 就在刚装好的依赖里。"""
    sys.path.insert(0, str(site))
    try:
        import pefile
    finally:
        sys.path.remove(str(site))
    pe = pefile.PE(str(library), fast_load=True)
    pe.parse_data_directories([pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])
    return [i.name.decode() for entry in pe.DIRECTORY_ENTRY_IMPORT if entry.dll.decode().lower() == dll for i in entry.imports]


def cut_off(prefix: Path) -> None:
    """Wine 会把里面的桌面、文稿、下载这些连到 Mac 上真正的文件夹，换成普通的空文件夹：里面的程序不该碰到自己的文件。"""
    for link in (prefix / "drive_c" / "users").glob("*/*"):
        if link.is_symlink():
            link.unlink()
            link.mkdir()
    (prefix / ".update-timestamp").write_text("disable\n", encoding="utf-8")  # 不让 Wine 以后自己再连上


class Toolbox:
    """都准备好以后，``bin`` 里有 wine、pyinstaller、vpk 三个命令，用法和 Windows 上的一样。"""

    def __init__(self, home: Path = HOME) -> None:
        self.home, self.downloads, self.bin, self.prefix = home, home / "downloads", home / "bin", home / "prefix"
        self.wine = home / WINE.name.removesuffix(".tar.xz")
        self.dotnet = home / DOTNET.name.removesuffix(".tar.gz")
        self.vpk = home / VPK.name.removesuffix(".nupkg")
        key = hashlib.sha256("\n".join([PYTHON.name, *pins()]).encode()).hexdigest()[:8]
        self.windows = home / f"windows-python-{key}"

    @contextmanager
    def busy(self) -> Iterator[None]:
        """几个对话可能同时打包，工具只有一份，排队用。用完关掉 Wine 留在后台的程序。"""
        import fcntl  # Windows 上没有，测试在那边也要能导入这个文件

        self.home.mkdir(parents=True, exist_ok=True)
        with open(self.home / "lock", "w") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                print("另一个对话正在打包，等它打完……", flush=True)
                fcntl.flock(f, fcntl.LOCK_EX)
            try:
                yield
            finally:
                if (self.bin / "wineserver").exists():
                    subprocess.run([self.bin / "wineserver", "-k"], capture_output=True)

    def prepare(self) -> None:
        missing = [(item, folder) for item, folder in ((WINE, self.wine), (DOTNET, self.dotnet), (VPK, self.vpk)) if not folder.exists()]
        items = [item for item, _ in missing]
        if not self.windows.exists():
            self.downloads.mkdir(parents=True, exist_ok=True)
            with ThreadPoolExecutor(6) as pool:
                items += [PYTHON, *pool.map(lambda pin: wheel(pin, self.downloads), pins())]
        got = {item: path for item, path in zip(items, fetch_all(items, self.downloads))}
        for item, folder in missing:
            for before in self.home.glob(re.match("[a-z-]+", folder.name)[0] + "*"):  # 换了版本，以前的用不着了
                shutil.rmtree(before)
            if item is WINE:
                shutil.rmtree(self.prefix, ignore_errors=True)  # C 盘是照着那一版 Wine 建的，跟着重做
            with fresh(folder) as draft:
                if item is VPK:  # 里面还有给别的 .NET 和别的系统用的，不要
                    unzip(got[item], draft, ("tools/net10.0/", "vendor/"))
                else:
                    subprocess.run(["tar", "-xf", got[item], "-C", draft], check=True)
        if not self.windows.exists():
            self._install_windows_python(got)
        self._write_commands()
        if not self.prefix.exists():
            self._make_prefix()
        cut_off(self.prefix)
        shutil.copy2(self.windows / STUB, self.prefix / "drive_c" / "windows" / "system32" / STUB)
        shutil.rmtree(self.downloads, ignore_errors=True)

    def _install_windows_python(self, got: dict[Download, Path]) -> None:
        for old in self.home.glob("windows-python-*"):  # 依赖换了版本，以前那套用不着了
            shutil.rmtree(old)
        with fresh(self.windows) as draft:
            unzip(got[PYTHON], draft, ("tools/",))
            site = draft / "tools" / "Lib" / "site-packages"
            for item, path in got.items():
                if item.name.endswith(".whl"):
                    unzip(path, site)
            names = imported_from(site / "PySide6" / "Qt6Core.dll", STUB, site)
            (draft / STUB).write_bytes(stub_dll(STUB, names))

    def _write_commands(self) -> None:
        wine = next(self.wine.glob("*.app/Contents/Resources/wine/bin/wine"))
        self.bin.mkdir(exist_ok=True)
        # 界面画在内存里就行（offscreen）：Qt 平常那套窗口要用的一个颜色管理功能，Wine 还没做，会卡住
        env = (f"export WINEPREFIX='{self.prefix}' WINEARCH=win64 WINEDEBUG=-all MVK_CONFIG_LOG_LEVEL=0 WINEQT_QPA_PLATFORM=offscreen "
               "WINEDLLOVERRIDES='winemenubuilder.exe=d;mscoree=d;mshtml=d'")
        for name, lines in {
            # Wine 留在后台的程序会一直占着输出，直接接管道的话等不到头，所以先写进文件，结束了再打印
            "wine": [env, "log=$(mktemp)", f"'{wine}' \"$@\" > \"$log\" 2>&1 < /dev/null", "code=$?", 'cat "$log"; rm -f "$log"', "exit $code"],
            "wineserver": [env, f"exec '{wine.with_name('wineserver')}' \"$@\""],
            "pyinstaller": [f"exec '{self.bin}/wine' '{self.windows}/tools/python.exe' -X utf8 -m PyInstaller \"$@\""],
            "vpk": [f"export DOTNET_ROOT='{self.dotnet}'",
                    f"exec '{self.dotnet}/dotnet' '{self.vpk}/tools/net10.0/any/vpk.dll' '[win]' \"$@\""],  # [win]：打 Windows 的包
        }.items():
            path = self.bin / name
            path.write_text("#!/bin/sh\n" + "\n".join(lines) + "\n", encoding="utf-8")
            path.chmod(0o755)

    def _make_prefix(self) -> None:
        """Wine 里的 C 盘。"""
        print("  准备 Wine 的 C 盘……", flush=True)
        done = subprocess.run([self.bin / "wine", "wineboot", "--init"], capture_output=True, encoding="utf-8", errors="replace")
        subprocess.run([self.bin / "wineserver", "-w"], capture_output=True)  # 等它写完
        if done.returncode or not (self.prefix / "drive_c" / "windows" / "system32").is_dir():
            shutil.rmtree(self.prefix, ignore_errors=True)
            raise PackError(f"Wine 用不起来：{done.stdout[-500:]}\nApple 芯片的 Mac 要先装 Rosetta：softwareupdate --install-rosetta")

    def env(self) -> dict[str, str]:
        """运行打包脚本用的环境变量。"""
        return {**os.environ, "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
                "GRANDMASTER_WINE": str(self.bin / "wine"), "GRANDMASTER_PYINSTALLER": str(self.bin / "pyinstaller")}
