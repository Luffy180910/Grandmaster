"""试装增量包：把它拼回完整包，再和新的完整包逐个文件比对。用户电脑上更新走的就是这一步。

用法：python packaging/check_delta.py <releases 目录>

拼的时候用上一个版本里的更新程序，因为用户装着的是上一版。增量包没有生成、拼不起来或者拼出来不对都返回 1；
没有上一个版本时不用查，返回 0。
"""

from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from grandmaster.system.update_sources import package_version  # noqa: E402
from grandmaster.version import version_key  # noqa: E402

UPDATER = "lib/app/Squirrel.exe"  # 装好以后叫 Update.exe
USUAL = 5.0  # MB。平时只改代码几百 KB，带新数据一两 MB；超过这么多就说出来是哪些文件，免得白白让人多下


def version(package: Path) -> str:
    return package_version(package.name)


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
    wine = os.environ.get("GRANDMASTER_WINE")  # 在 Mac 上打包时（tools/pack_mac.py）用它运行 Windows 程序
    args = [*([wine] if wine else []), updater, "--silent", "--log", log, "patch", "--old", old, "--delta", delta, "--output", out]
    done = subprocess.run([str(a) for a in args], timeout=600, capture_output=True)
    if done.returncode or not out.exists():
        tail = log.read_text(encoding="utf-8", errors="replace")[-2000:] if log.exists() else ""
        raise RuntimeError(f"更新程序返回 {done.returncode}\n{tail}")


def biggest_changes(old: Path, new: Path, count: int = 8) -> str:
    """新版本里和上一版不一样的文件，压缩以后大的在前。"""
    before, after = contents(old), contents(new)
    with zipfile.ZipFile(new) as z:
        changed = sorted((i.compress_size / 1e6, i.filename) for i in z.infolist() if after.get(i.filename) != before.get(i.filename))
    return "、".join(f"{name.removeprefix('lib/app/')}（{size:.1f} MB）" for size, name in changed[:-count - 1:-1])


def compare(old: Path, delta: Path, new: Path) -> str:
    """把增量包装到 old 上，和 new 比。返回一句说明，有问题时抛 ``RuntimeError``。"""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp).resolve() / "rebuilt.nupkg"
        rebuild(old.resolve(), delta.resolve(), out)
        got, want = contents(out), contents(new)
    wrong = sorted(name for name in got.keys() | want.keys() if got.get(name) != want.get(name))
    if wrong:
        raise RuntimeError(f"拼出来有 {len(wrong)} 个文件不对：" + "、".join(wrong[:10]))
    size = [p.stat().st_size / 1e6 for p in (delta, new)]
    said = f"增量包可以用：{size[0]:.1f} MB（完整包 {size[1]:.1f} MB），从 {old.name} 拼回去的 {len(want)} 个文件全部一致"
    if size[0] > USUAL:
        said += f"\n::warning::增量包有 {size[0]:.1f} MB，比平时大。变了的文件里最大的：{biggest_changes(old, new)}"
    return said


def check(releases: Path) -> str:
    """试装目录里最新版本的增量包，返回一句说明，有问题时抛 ``RuntimeError``。"""
    fulls = sorted(releases.glob("*-full.nupkg"), key=lambda p: version_key(version(p)))
    if len(fulls) < 2:
        return "没有上一个版本，不用试装"
    old, new = fulls[-2:]
    delta = next((p for p in releases.glob("*-delta.nupkg") if version(p) == version(new)), None)
    if delta is None:
        raise RuntimeError(f"没有从 {old.name} 到 {new.name} 的增量包")
    return compare(old, delta, new)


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
