"""程序自动更新（Velopack，更新包放在 GitHub Releases）。

Velopack 会在 GitHub 上按版本找增量包：只改了代码的版本通常几百 KB，每周新数据只差数据文件。
只有通过 Velopack 安装包或免安装包运行的程序才能自动更新；源码运行或旧版手动解压包会得到
:class:`UpdaterUnavailable`。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

REPO_URL = "https://github.com/Luffy180910/hex-aram-assistant"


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


def summarize(info) -> AvailableUpdate:
    """把 velopack.UpdateInfo 整理成界面要用的信息（版本、下载大小、是否增量）。"""
    target = _attr(info, "TargetFullRelease", "target_full_release")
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
        if progress is None:
            self.manager().download_updates(update.info)
        else:
            self.manager().download_updates(update.info, progress)

    def apply_and_restart(self, update: AvailableUpdate) -> None:
        self.manager().apply_updates_and_restart(update.info)

    def apply_on_exit(self, update: AvailableUpdate) -> None:
        """程序退出后静默安装，下次打开就是新版本。"""
        self.manager().wait_exit_then_apply_updates(update.info, True, False, None)
