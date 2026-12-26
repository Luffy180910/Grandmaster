"""打包：把程序、数据和说明放进 dist/Grandmaster。云端（build_windows.ps1）和本机（tools/pack_mac.py）用的是同一个。

用法：python packaging/build_app.py    constraints.txt 里的依赖要先装好。程序里放什么见 grandmaster.spec

数据从哪来看三个环境变量，都不设就不带数据：

- GRANDMASTER_DATA_REPO：aramhex-data 的本地克隆，把两个模式的最新数据和图标打进去；
- GRANDMASTER_TFTSTATS_REPO：tftstats-site 的本地克隆，不设就不带云顶统计；
- GRANDMASTER_PREVIOUS_DATA：上一个版本的 data 目录，这次下不到的从里面拿。只设这一个时整个照搬，不联网。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
APP = DIST / "Grandmaster"
DATA = DIST / "data"  # 数据先放这里：PyInstaller 收尾时会清空 dist/Grandmaster
NOTES = DIST / "data_notes.md"  # 发布说明里讲数据的那一段
# 在 Mac 上要用 Wine 运行 Windows 版的 PyInstaller（tools/pack_mac.py），别处就用这个 Python 里装的
PYINSTALLER = [os.environ["GRANDMASTER_PYINSTALLER"]] if "GRANDMASTER_PYINSTALLER" in os.environ else [sys.executable, "-m", "PyInstaller"]


class BuildError(RuntimeError):
    pass


def run(*args: object, quiet: bool = False) -> str:
    """运行一个命令，没成功就抛 ``BuildError``。quiet 是先不打印，把内容交回来。"""
    started = time.monotonic()
    kept = {"stdout": subprocess.PIPE, "stderr": subprocess.STDOUT} if quiet else {}
    done = subprocess.run([str(a) for a in args], cwd=ROOT, encoding="utf-8", errors="replace",
                          env={**os.environ, "PYTHONUTF8": "1"}, **kept)
    name = next((Path(a).name for a in map(str, args[1:]) if a.endswith((".py", ".spec"))), Path(str(args[0])).name)
    if done.returncode:
        raise BuildError(f"{name} 没成功，返回 {done.returncode}\n{done.stdout or ''}")
    return (done.stdout or "") + f"{name} 用了 {time.monotonic() - started:.0f} 秒\n"


def prepare_data() -> str:
    """把两个模式的数据和图标放到 DATA，返回打印的内容。"""
    repo, stats, previous = (os.environ.get(f"GRANDMASTER_{name}") for name in ("DATA_REPO", "TFTSTATS_REPO", "PREVIOUS_DATA"))
    shutil.rmtree(DATA, ignore_errors=True)
    if not repo:
        if previous:
            shutil.copytree(previous, DATA)
        return f"数据照搬 {previous}\n" if previous else "这个包不带数据\n"
    common = ["--notes", NOTES, *(["--previous", previous] if previous else [])]
    said = run(sys.executable, "packaging/bundle_data.py", repo, DATA, *common, "--icons", "--strict-icons", quiet=True)
    return said + run(sys.executable, "packaging/bundle_tft.py", DATA, *common, *(["--tftstats", stats] if stats else []), quiet=True)


def build() -> None:
    DIST.mkdir(exist_ok=True)
    with ThreadPoolExecutor(1) as pool:  # 两边互不相干，各要十几秒，同时做
        data = pool.submit(prepare_data)
        said = run(*PYINSTALLER, "--noconfirm", "--clean", "packaging/grandmaster.spec")
        print(said, data.result(), sep="", end="", flush=True)  # 数据那边的话等到这时才打印，不和 PyInstaller 的混在一起
    if DATA.exists():
        DATA.rename(APP / "data")
    shutil.copy2(ROOT / "README.md", APP)
    # vpk 自带的 zstd 打不开中文名的文件，这种文件一变，增量包就生成不出来
    if bad := [str(p.relative_to(APP)) for p in APP.rglob("*") if not p.name.isascii()]:
        raise BuildError("包里的文件名只能用英文：" + "、".join(bad))


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # GitHub 的 Windows 机器默认 cp1252，打印中文会报错
    try:
        build()
    except BuildError as exc:
        print(f"打包没成功：{exc}")
        return 1
    print(f"打好了：{APP}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
