"""试装增量包：把它拼回完整包，再和新的完整包逐个文件比对。用户电脑上更新走的就是这一步。

用法：python packaging/check_delta.py <releases 目录>

拼的时候用上一个版本里的更新程序，因为用户装着的是上一版。增量包没有生成、拼不起来或者拼出来不对都返回 1；
没有上一个版本时不用查，返回 0。
"""

from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

UPDATER = "lib/app/Squirrel.exe"  # 装好以后叫 Update.exe


def version(package: Path) -> tuple[int, ...]:
    """HaidouAssistant-0.16.29-full.nupkg → (0, 16, 29)"""
    found = re.search(r"-(\d+(?:\.\d+)+)-(?:full|delta)$", package.stem)
    return tuple(int(x) for x in found.group(1).split(".")) if found else ()


def contents(package: Path) -> dict[str, str]:
    """包里每个文件的校验值。"""
    with zipfile.ZipFile(package) as z:
        return {i.filename: hashlib.sha256(z.read(i)).hexdigest() for i in z.infolist() if not i.is_dir()}


def rebuild(old: Path, delta: Path, out: Path) -> None:
    with zipfile.ZipFile(old) as z:
        updater = out.with_name("Update.exe")
        updater.write_bytes(z.read(UPDATER))
        updater.chmod(0o755)
    log = out.with_name("patch.log")
    args = [updater, "--silent", "--log", log, "patch", "--old", old, "--delta", delta, "--output", out]
    done = subprocess.run([str(a) for a in args], timeout=600, capture_output=True)
    if done.returncode or not out.exists():
        tail = log.read_text(encoding="utf-8", errors="replace")[-2000:] if log.exists() else ""
        raise RuntimeError(f"更新程序返回 {done.returncode}\n{tail}")


def check(releases: Path) -> str:
    """返回一句说明，有问题时抛 ``RuntimeError``。"""
    fulls = sorted(releases.glob("*-full.nupkg"), key=version)
    if len(fulls) < 2:
        return "没有上一个版本，不用试装"
    old, new = fulls[-2:]
    delta = next((p for p in releases.glob("*-delta.nupkg") if version(p) == version(new)), None)
    if delta is None:
        raise RuntimeError(f"没有从 {old.name} 到 {new.name} 的增量包")
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp).resolve() / "rebuilt.nupkg"
        rebuild(old.resolve(), delta.resolve(), out)
        got, want = contents(out), contents(new)
    wrong = sorted(name for name in got.keys() | want.keys() if got.get(name) != want.get(name))
    if wrong:
        raise RuntimeError(f"拼出来有 {len(wrong)} 个文件不对：" + "、".join(wrong[:10]))
    size = [p.stat().st_size / 1e6 for p in (delta, new)]
    return f"增量包可以用：{size[0]:.1f} MB（完整包 {size[1]:.1f} MB），从 {old.name} 拼回去的 {len(want)} 个文件全部一致"


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # GitHub 的 Windows 机器默认 cp1252，打印中文会报错
    ap = argparse.ArgumentParser()
    ap.add_argument("releases", type=Path)
    try:
        print(check(ap.parse_args(argv).releases))
    except (RuntimeError, OSError, zipfile.BadZipFile, subprocess.TimeoutExpired) as exc:
        print(f"增量包不能用：{exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
