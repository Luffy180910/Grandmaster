"""程序自动更新（Velopack，更新包放在 GitHub Releases）。

Velopack 会在 GitHub 上按版本找增量包：只改了代码的版本通常几百 KB，每周新数据只差数据文件。
增量包要在本地已有上一版完整包时才能用；免安装版解压后本地没有完整包，第一次更新要下载 40 多 MB
的完整包。国内连 GitHub 下载大文件经常断，所以完整包由这里自己断点续传地下好放进 packages 目录，
Velopack 看到文件已经在了就直接用（文件按清单里的 SHA-256 校验过）。

只有通过 Velopack 安装包或免安装包运行的程序才能自动更新；源码运行或旧版手动解压包会得到
:class:`UpdaterUnavailable`。
"""

from __future__ import annotations

import hashlib
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

REPO_URL = "https://github.com/Luffy180910/hex-aram-assistant"
PACK_ID = "HaidouAssistant"
DOWNLOAD_URL = REPO_URL + "/releases/download/v{version}/{file}"
DOWNLOAD_TIMEOUT = (8.0, 30.0)  # (连接, 两次收到数据之间)
DOWNLOAD_ATTEMPTS = 6
CHUNK = 256 * 1024


def install_root() -> Path | None:
    """Velopack 安装目录（程序在它的 current 子目录里）；不是用安装包或免安装包运行时返回 None。"""
    if not getattr(sys, "frozen", False):
        return None
    exe = Path(sys.executable).resolve()
    if exe.parent.name.lower() != "current":
        return None
    return exe.parent.parent


def _writable(directory: Path) -> bool:
    try:
        probe = directory / f".hexaram-write-test-{os.getpid()}"
        probe.write_bytes(b"")
        probe.unlink()
        return True
    except OSError:
        return False


def packages_dir(root: Path | None = None) -> Path | None:
    """Velopack 放更新包的目录：安装目录可写时是 安装目录/packages，否则在 %LOCALAPPDATA%/HaidouAssistant/packages。"""
    root = root or install_root()
    if root is None:
        return None
    if _writable(root):
        return root / "packages"
    base = os.environ.get("LOCALAPPDATA")
    return Path(base) / PACK_ID / "packages" if base else root / "packages"


def velopack_log() -> Path | None:
    """Velopack 自己的日志（检查、下载、安装更新的详细过程）。"""
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        return None
    for name in (f"velopack_{PACK_ID}.log", "velopack.log"):
        path = Path(base) / "velopack" / name
        if path.exists():
            return path
    return None


def update_diagnostics(state: dict | None = None, lines: int = 120) -> str:
    """「复制更新日志」用：版本、安装方式、packages 目录里有什么、Velopack 日志最后几行。"""
    from hexaram.version import app_version

    root = install_root()
    out = [f"程序版本：{app_version()}"]
    if state:
        out.append(f"更新状态：{state.get('state')}，{state.get('text', '')}")
    if root is None:
        out.append("安装方式：不是安装包或免安装包（源码运行或旧版手动解压），不能自动更新")
    else:
        portable = (root / ".portable").exists()
        out.append(f"安装方式：{'免安装版' if portable else '安装版'}，目录 {root}")
        pkgs = packages_dir(root)
        if pkgs is not None and pkgs.exists():
            files = sorted(pkgs.iterdir())
            out.append(f"更新包目录 {pkgs}：" + ("、".join(f"{f.name}（{f.stat().st_size / 1048576:.1f} MB）" for f in files) or "空"))
        else:
            out.append(f"更新包目录 {pkgs}：不存在（免安装版第一次更新会下载完整包）")
    log = velopack_log()
    if log is None:
        out.append("没有找到 Velopack 日志")
    else:
        try:
            tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:]
        except OSError as exc:
            tail = [f"读取失败：{exc}"]
        out.append(f"Velopack 日志（{log}，最后 {len(tail)} 行）：")
        out.extend(tail)
    return "\n".join(out)


class UpdaterUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class AvailableUpdate:
    version: str
    download_bytes: int
    is_delta: bool
    notes: str
    info: object  # velopack.UpdateInfo

    @property
    def download_text(self) -> str:
        mb = self.download_bytes / 1024 / 1024
        return f"{mb:.1f} MB" if mb >= 1 else f"{max(1, round(self.download_bytes / 1024))} KB"


def _attr(obj, *names, default=None):
    for n in names:
        if hasattr(obj, n):
            return getattr(obj, n)
    return default


def _asset(info):
    return _attr(info, "TargetFullRelease", "target_full_release")


def summarize(info) -> AvailableUpdate:
    """把 velopack.UpdateInfo 整理成界面要用的信息（版本、下载大小、是否增量）。"""
    target = _asset(info)
    deltas = list(_attr(info, "DeltasToTarget", "deltas_to_target", default=[]) or [])
    version = str(_attr(target, "Version", "version", default="?"))
    if deltas:
        size = sum(int(_attr(d, "Size", "size", default=0) or 0) for d in deltas)
    else:
        size = int(_attr(target, "Size", "size", default=0) or 0)
    notes = str(_attr(target, "NotesMarkdown", "notes_markdown", default="") or "")
    return AvailableUpdate(version, size, bool(deltas), notes, info)


class AppUpdater:
    def __init__(self, repo_url: str = REPO_URL) -> None:
        self.repo_url = repo_url
        self._manager = None

    def manager(self):
        if self._manager is None:
            try:
                import velopack
            except ImportError as exc:
                raise UpdaterUnavailable("没有安装 velopack") from exc
            try:
                self._manager = velopack.UpdateManager(velopack.GithubSource(self.repo_url, None, False))
            except Exception as exc:  # 未通过 Velopack 安装（源码运行、旧版手动解压包）
                raise UpdaterUnavailable("当前不是用安装包或免安装包运行的，无法自动更新") from exc
        return self._manager

    def current_version(self) -> str | None:
        try:
            return str(self.manager().get_current_version())
        except Exception:
            return None

    def check(self) -> AvailableUpdate | None:
        info = self.manager().check_for_updates()
        return summarize(info) if info else None

    def download(self, update: AvailableUpdate, progress: Callable[[int], None] | None = None) -> None:
        if not update.is_delta:
            # 没有增量包可用：先自己断点续传地下载完整包；失败了再交给 Velopack 自己下
            try:
                prefetch_full_package(update, progress)
            except Exception:
                pass
        if progress is None:
            self.manager().download_updates(update.info)
        else:
            self.manager().download_updates(update.info, progress)

    def apply_and_restart(self, update: AvailableUpdate) -> None:
        self.manager().apply_updates_and_restart(update.info)

    def apply_on_exit(self, update: AvailableUpdate) -> None:
        """程序退出后静默安装，下次打开就是新版本。"""
        self.manager().wait_exit_then_apply_updates(update.info, True, False, None)


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def prefetch_full_package(
    update: AvailableUpdate,
    progress: Callable[[int], None] | None = None,
    session=None,
    directory: Path | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> Path | None:
    """断点续传地把完整包下载到 packages 目录，按清单里的 SHA-256 校验；成功返回文件路径。

    网络断了会接着已经下好的部分继续（这次没下完，下次打开程序还能接着下）。
    """
    asset = _asset(update.info)
    file_name = str(_attr(asset, "FileName", "file_name", default="") or "")
    sha256 = str(_attr(asset, "SHA256", "sha256", default="") or "").lower()
    size = int(_attr(asset, "Size", "size", default=0) or 0)
    if not file_name or not sha256:
        return None
    folder = directory or packages_dir()
    if folder is None:
        return None
    folder.mkdir(parents=True, exist_ok=True)
    final = folder / file_name
    if final.exists() and _file_sha256(final) == sha256:
        return final
    part = folder / (file_name + ".hexdl")  # Velopack 会清理 *.partial，这里用自己的后缀
    url = DOWNLOAD_URL.format(version=update.version, file=file_name)
    if session is None:
        import requests

        session = requests.Session()
        session.headers["User-Agent"] = "hex-aram-assistant"

    last_error: Exception | None = None
    for attempt in range(DOWNLOAD_ATTEMPTS):
        have = part.stat().st_size if part.exists() else 0
        if size and have >= size:
            break
        headers = {"Range": f"bytes={have}-"} if have else {}
        try:
            with session.get(url, headers=headers, stream=True, timeout=DOWNLOAD_TIMEOUT) as resp:
                status = getattr(resp, "status_code", 200)
                if status == 416:  # 已经下完
                    break
                if status not in (200, 206):
                    raise OSError(f"HTTP {status}")
                mode = "ab" if status == 206 and have else "wb"
                if mode == "wb":
                    have = 0
                with open(part, mode) as f:
                    for chunk in resp.iter_content(CHUNK):
                        if not chunk:
                            continue
                        f.write(chunk)
                        have += len(chunk)
                        if progress and size:
                            progress(min(99, int(have * 100 / size)))
            if not size or have >= size:
                break
        except Exception as exc:  # 断线、超时：等一会儿接着下
            last_error = exc
            sleep(min(30.0, 2.0 * (attempt + 1)))
    if not part.exists() or (size and part.stat().st_size < size):
        raise OSError(f"完整包没有下完：{last_error}")
    if _file_sha256(part) != sha256:
        part.unlink(missing_ok=True)
        raise OSError("完整包校验失败，已删除，下次重新下载")
    os.replace(part, final)
    return final
