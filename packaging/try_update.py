"""真的更新一次：假装装着上一个版本，用仓库里的更新代码从国内和 GitHub 各更新到最新版本。

用法（Windows）：python packaging/try_update.py

改了更新相关的代码，合并前由 release.yml 在 refactor/ 分支上运行。更新代码要是坏了，装出去的软件就再也收不到更新，
没法远程修好，所以要在真实的网络和真实的更新程序上试过。
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from check_delta import UPDATER, contents
from mirror_cnb import fetch, log, recent_releases  # 它会把 src 加进搜索路径，要放在 hexaram 前面

from hexaram.system.update_sources import SOURCES, UpdateSource
from hexaram.system.updater import PACK_ID, AppUpdater


def full_package(release: dict, folder: Path) -> Path:
    asset = next(a for a in release["assets"] if a["name"].endswith("-full.nupkg"))
    fetch(asset, folder / asset["name"])
    return folder / asset["name"]


def pretend_installed(package: Path, root: Path):
    """摆出一个装好的样子，返回给 Velopack 用的位置信息。"""
    import velopack

    for name in ("current", "packages"):
        (root / name).mkdir(parents=True)
    shutil.copy(package, root / "packages")
    with zipfile.ZipFile(package) as z:
        (root / "Update.exe").write_bytes(z.read(UPDATER))
        (root / "current" / "sq.version").write_bytes(z.read("lib/app/sq.version"))
    return velopack.VelopackLocatorConfig(root, root / "Update.exe", root / "packages", root / "current" / "sq.version",
                                          root / "current", False)


def try_source(source: UpdateSource, old: Path, new: Path, want: dict[str, str]) -> str:
    """从这个地址更新一次，返回一句说明；不对就抛 ``RuntimeError``。"""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        root = Path(tmp).resolve() / PACK_ID
        updater = AppUpdater([source], pretend_installed(old, root))
        started = time.monotonic()
        found = updater.check()
        if found is None or not new.name.startswith(f"{PACK_ID}-{found.version}-"):
            raise RuntimeError(f"没有查到新版本：{updater.trace}")
        updater.download(found)
        if contents(root / "packages" / new.name) != want:
            raise RuntimeError("更新出来的文件和发布的不一样")
        kind = "增量" if found.is_delta else "完整"
        return f"更新到 v{found.version}，{kind}更新 {found.download_text}，用了 {time.monotonic() - started:.0f} 秒，文件全部一致"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # GitHub 的 Windows 机器默认 cp1252，打印中文会报错
    latest, previous = recent_releases()[:2]
    failed = 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        old, new = full_package(previous, Path(tmp)), full_package(latest, Path(tmp))
        want = contents(new)
        for source in SOURCES:
            try:
                log(f"{source.name}：从 {previous['tag_name']} {try_source(source, old, new, want)}")
            except Exception as exc:  # noqa: BLE001  每个地址都要试
                failed += 1
                log(f"::error::{source.name}：更新没成功，{exc}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
