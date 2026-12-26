"""真的更新一次：假装装着某个版本，用仓库里的更新代码更新，再像关掉软件那样装上，看装好的文件对不对。

用法（Windows）：python packaging/try_update.py

- 装着上一个正式版：从国内和 GitHub 各更新到最新的正式版。刚换过频道、还没有上一版时，装成更早的免安装版，下完整包
- 有试用版时：装着最新的正式版、打开开关，各更新到试用版；装着试用版、关掉开关，装回正式版；没打开开关的什么都收不到

改了更新相关的代码，合并前由 release.yml 在 refactor/ 分支上运行。更新代码要是坏了，装出去的软件就再也收不到更新，
没法远程修好，所以要在真实的网络和真实的更新程序上试过。
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from check_delta import UPDATER, contents, version
from mirror_cnb import fetch, log, recent_releases, request, trial_release  # 它会把 src 加进搜索路径，要放在 grandmaster 前面

from grandmaster.system.update_sources import SOURCES, TRIAL_SOURCES
from grandmaster.system.updater import PACK_ID, AppUpdater
from grandmaster.version import is_trial, version_key

ALL = {s.name: s for s in (*SOURCES, *TRIAL_SOURCES)}
INSTALL_TIMEOUT = 120


def full_package(release: dict, folder: Path, name: str | None = None) -> Path:
    asset = next(a for a in release["assets"] if (a["name"] == name if name else a["name"].endswith("-full.nupkg")))
    fetch(asset, folder / asset["name"])
    return folder / asset["name"]


def locator(root: Path):
    import velopack

    return velopack.VelopackLocatorConfig(root, root / "Update.exe", root / "packages", root / "current" / "sq.version",
                                          root / "current", False)


def channel(release: dict) -> str:
    """这个版本是哪个频道的，看清单的名字：releases.windows.json → windows。装着一个频道的收不到另一个频道的更新。"""
    return next((m[1] for a in release["assets"] if (m := re.fullmatch(r"releases\.(\w+)\.json", a["name"]))), "")


def pretend_installed(package: Path, root: Path, portable: bool = False) -> None:
    """摆出一个装好的样子。portable：改成很早的版本，本机也没有完整包，像刚解压的免安装版。"""
    for name in ("current", "packages"):
        (root / name).mkdir(parents=True)
    with zipfile.ZipFile(package) as z:
        (root / "Update.exe").write_bytes(z.read(UPDATER))
        manifest = z.read("lib/app/sq.version")
    if portable:
        manifest = re.sub(rb"<version>[^<]+", b"<version>0.0.1", manifest, count=1)
    else:
        shutil.copy(package, root / "packages")
    (root / "current" / "sq.version").write_bytes(manifest)


def update(root: Path, names: list[str], back: bool) -> dict:
    """软件里那一段：检查、下载、关掉时安装。在单独的进程里跑，因为更新程序要等它退出才动手。"""
    updater = AppUpdater([ALL[name] for name in names], locator(root), back_to_stable=back)
    started = time.monotonic()
    found = updater.check()
    if found is None:
        return {"trace": updater.trace, "version": None}
    updater.download(found)
    seconds = time.monotonic() - started
    left = sorted(p.name for p in (root / "packages").glob("*.nupkg"))
    updater.apply_on_exit(found)
    return {"trace": updater.trace, "version": found.version, "seconds": seconds, "left": left,
            "kind": f"{'增量' if found.is_delta else '完整'}更新 {found.download_text}"}


def installed_version(root: Path) -> str:
    try:
        return re.search(r"<version>([^<]+)</version>", (root / "current" / "sq.version").read_text(encoding="utf-8")).group(1)
    except (OSError, AttributeError):
        return ""


def installed_files(root: Path) -> dict[str, str]:
    current = root / "current"
    return {p.relative_to(current).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in current.rglob("*") if p.is_file()}


def app_files(package: Path) -> dict[str, str]:
    """装好以后 current 目录里该有的文件：包里 lib/app/ 下面的，除了更新程序和启动器。"""
    prefix = "lib/app/"
    return {name.removeprefix(prefix): digest for name, digest in contents(package).items()
            if name.startswith(prefix) and name != UPDATER and not name.endswith("_ExecutionStub.exe")}


def attempt(what: str, names: list[str], old: Path, new: Path | None, back: bool = False, portable: bool = False) -> bool:
    """装着 old 更新一次，new 是应该更新到的版本，None 是不该有更新。返回对不对。"""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        root = Path(tmp).resolve() / PACK_ID
        pretend_installed(old, root, portable)
        done = subprocess.run([sys.executable, __file__, "--update", json.dumps([str(root), names, back])],
                              capture_output=True, encoding="utf-8", timeout=600)
        try:
            if done.returncode:
                raise RuntimeError((done.stderr or done.stdout).strip()[-1500:])
            result = json.loads(done.stdout.splitlines()[-1])
            want = version(new) if new else None
            if result["version"] != want:
                raise RuntimeError(f"应该是 {want or '没有更新'}，查到的是 {result['version'] or '没有更新'}：{result['trace']}")
            if new is None:
                log(f"{what}：没有收到更新，对的")
                return True
            deadline = time.monotonic() + INSTALL_TIMEOUT
            while installed_version(root) != want:
                if time.monotonic() > deadline:
                    raise RuntimeError(f"等了 {INSTALL_TIMEOUT} 秒还没装上")
                time.sleep(0.5)
            got, right = installed_files(root), app_files(new)
            if wrong := sorted(n for n in got.keys() | right.keys() if got.get(n) != right.get(n)):
                raise RuntimeError(f"装好的文件有 {len(wrong)} 个不对：{wrong[:8]}")
            if newer := [n for n in result["left"] if version_key(version(Path(n))) > version_key(want)]:
                raise RuntimeError(f"还留着更新的包，下次打开又会装回去：{newer}")
            log(f"{what}：更新到 {want}，{result['kind']}，{result['seconds']:.0f} 秒下好，装上以后 {len(right)} 个文件全部一致")
            return True
        except (RuntimeError, ValueError, KeyError, IndexError) as exc:
            log(f"::error::{what}：没成功，{exc}")
            return False


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # GitHub 的 Windows 机器默认 cp1252，打印中文会报错
    if len(sys.argv) > 1 and sys.argv[1] == "--update":
        root, names, back = json.loads(sys.argv[2])
        print(json.dumps(update(Path(root), names, back)), flush=True)
        return 0
    latest, *older = recent_releases()
    previous = next((r for r in older if channel(r) == channel(latest)), None)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        stable = full_package(latest, Path(tmp))
        if previous is not None:
            old = full_package(previous, Path(tmp))
            right = [attempt(f"{s.name}：装着 {previous['tag_name']}", [s.name], old, stable) for s in SOURCES]
        else:
            right = [attempt(f"{s.name}：装着更早的免安装版", [s.name], stable, stable, portable=True) for s in SOURCES]
        release = trial_release()
        if release is not None and channel(release) == channel(latest):
            feed = next(a for a in release["assets"] if a["name"] == f"releases.{channel(release)}.json")
            with request("GET", feed["browser_download_url"]) as resp:
                newest = next(e for e in json.loads(resp.read().decode("utf-8-sig"))["Assets"] if e["Type"] == "Full")
            if is_trial(newest["Version"]) and version_key(newest["Version"]) > version_key(version(stable)):
                trial = full_package(release, Path(tmp), newest["FileName"])
                right += [attempt(f"{s.name}：装着 {latest['tag_name']}、打开了开关", [s.name], stable, trial) for s in TRIAL_SOURCES]
                right += [attempt(f"{s.name}：装着试用版、关掉了开关", [s.name], trial, stable, back=True) for s in SOURCES]
                right.append(attempt("没打开开关的人", [s.name for s in SOURCES], stable, None))
    return 0 if all(right) else 1


if __name__ == "__main__":
    raise SystemExit(main())
