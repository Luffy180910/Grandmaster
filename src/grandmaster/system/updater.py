"""程序自动更新（Velopack）。从哪里下见 :mod:`grandmaster.system.update_sources`：先查国内，不行再查 GitHub。

Velopack 会按版本找增量包：只改了代码的版本通常几百 KB，每周新数据只差数据文件。
增量包要在本地已有上一版完整包时才能用；免安装版解压后本地没有完整包，第一次更新要下载 50 多 MB
的完整包。大文件下到一半经常断，所以完整包由这里自己断点续传地下好放进 packages 目录，
Velopack 看到文件已经在了就直接用（文件按清单里的 SHA-256 校验过）。

中间有哪一版没有增量包时，Velopack 不会发现，会先下载增量包、装不上，再自己去下完整包，那一步不能续传。
所以它失败以后也改由这里下完整包。

打开了试用版开关的人先查试用版。装着试用版时只跟着试用版走，正式版里可能还没有正在试的改动；关掉开关就装回正式版，
这时只能下完整包：增量包是和上一个正式版比着做的，装在试用版上会拼错。

Velopack 的网络请求默认没有超时：国内连 GitHub 经常「连上了但收不到数据」，检查会永远停在那里。所以检查
和下载都放在单独的线程里限时等待。检查时几个地址同时问，听谁的见 :mod:`grandmaster.system.update_ask`。

只有通过 Velopack 安装包或免安装包运行的程序才能自动更新；源码运行或旧版手动解压包会得到
:class:`UpdaterUnavailable`。
"""

from __future__ import annotations

import hashlib
import os
import sys
import threading
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, Sequence

from grandmaster.system.update_ask import NoAnswer, Round
from grandmaster.system.update_sources import SOURCES, UpdateSource, package_version
from grandmaster.version import USER_AGENT, app_version, is_trial, version_key

PACK_ID = "Grandmaster"
DOWNLOAD_TIMEOUT = (8.0, 30.0)  # (连接, 两次收到数据之间)
DOWNLOAD_ATTEMPTS = 8
CHUNK = 256 * 1024
CHECK_TIMEOUT = 20.0  # 检查新版本最多等多久，几个地址同时问，一起算
CONFIRM_TIMEOUT = 3.0  # 国内已经说没有新版本，等 GitHub 确认最多等到第几秒；反过来 GitHub 先答了，也给国内留这么久
STALL_TIMEOUT = 180.0  # 下载时多久没有任何进展算卡住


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
        probe = directory / f".grandmaster-write-test-{os.getpid()}"
        probe.write_bytes(b"")
        probe.unlink()
        return True
    except OSError:
        return False


def packages_dir(root: Path | None = None) -> Path | None:
    """Velopack 放更新包的目录：安装目录可写时是 安装目录/packages，否则在 %LOCALAPPDATA%/Grandmaster/packages。"""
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


def update_diagnostics(state: dict | None = None, trace: Sequence[str] = (), lines: int = 120) -> str:
    """「复制更新日志」用：版本、上次检查时每个地址的结果、安装方式、packages 目录里有什么、Velopack 日志最后几行。"""
    root = install_root()
    out = [f"程序版本：{app_version()}"]
    if state:
        out.append(f"更新状态：{state.get('state')}，{state.get('text', '')}")
    if trace:
        out.append("上次检查：" + "；".join(trace))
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


class UpdateCheckFailed(RuntimeError):
    """所有地址都没连上，不知道有没有新版本（不能当成「已是最新」）。"""


def run_limited(fn: Callable[[], object], idle: float, last_activity: Callable[[], float] | None = None):
    """在单独的线程里运行 fn，超过 idle 秒没有结果（或没有进展）就抛 TimeoutError。

    卡住的线程没法强行结束，只能留在后台；它是守护线程，不影响程序退出。
    """
    done = threading.Event()
    box: dict[str, object] = {}

    def job() -> None:
        try:
            box["value"] = fn()
        except BaseException as exc:  # noqa: BLE001  原样交给调用者
            box["error"] = exc
        finally:
            done.set()

    started = time.monotonic()
    threading.Thread(target=job, name="grandmaster-update", daemon=True).start()
    while not done.wait(min(0.5, idle)):
        since = max(started, last_activity() if last_activity else 0.0)
        if time.monotonic() - since > idle:
            raise TimeoutError(f"{idle:.0f} 秒没有响应")
    if "error" in box:
        raise box["error"]  # type: ignore[misc]
    return box.get("value")


@dataclass(frozen=True)
class AvailableUpdate:
    version: str
    download_bytes: int
    is_delta: bool
    notes: str
    info: object  # velopack.UpdateInfo
    is_downgrade: bool = False  # 从试用版装回比它旧的正式版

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
    return AvailableUpdate(version, size, bool(deltas), notes, info, bool(_attr(info, "IsDowngrade", default=False)))


class AppUpdater:
    def __init__(self, sources: Sequence[UpdateSource] = SOURCES, locator=None, check_timeout: float = CHECK_TIMEOUT,
                 confirm_timeout: float = CONFIRM_TIMEOUT, stall_timeout: float = STALL_TIMEOUT,
                 back_to_stable: bool = False) -> None:
        self.check_timeout, self.confirm_timeout, self.stall_timeout = check_timeout, confirm_timeout, stall_timeout
        self.back_to_stable = back_to_stable  # 现在装着试用版，要换回正式版，哪怕正式版比较旧
        self.trace: list[str] = []  # 上次检查时每个地址的结果
        self._sources = tuple(sources)
        self._locator = locator  # 测试用
        self._managers: dict[int, object] = {}
        self._active = 0  # 上次检查有结果的是哪个地址，下载也用它

    def manager(self, index: int | None = None):
        index = self._active if index is None else index
        if index not in self._managers:
            try:
                import velopack
            except ImportError as exc:
                raise UpdaterUnavailable("没有安装 velopack") from exc
            try:
                source = self._sources[index].make(velopack)
                options = velopack.UpdateOptions(True, 10) if self.back_to_stable else None  # True：可以装比现在旧的
                self._managers[index] = velopack.UpdateManager(source, options, self._locator)
            except Exception as exc:  # 未通过 Velopack 安装（源码运行、旧版手动解压包）
                raise UpdaterUnavailable("当前不是用安装包或免安装包运行的，无法自动更新") from exc
        return self._managers[index]

    def current_version(self) -> str | None:
        try:
            return str(self.manager().get_current_version())
        except Exception:
            return None

    def check(self, patient: bool = False) -> AvailableUpdate | None:
        """有新版本时返回它，确实是最新时返回 None；所有地址都没连上时抛 :class:`UpdateCheckFailed`。

        有试用版的地址时先看它们，没有新的再看正式版；都是同时问的。patient：后台自己查的，没有人在等，
        国内说没有新版本时，多等一会儿 GitHub 的确认。
        """
        managers = [self.manager(i) for i in range(len(self._sources))]  # 不是装好的程序时，在这里就会报出来
        asking = Round([(source, lambda s=source, m=manager: self._ask(s, m)) for source, manager in zip(self._sources, managers)])
        confirm = self.check_timeout if patient else self.confirm_timeout
        best, failed = None, False
        for trial in (True, False):
            group = [a for a in asking.answers if a.source.trial is trial]
            try:
                if group and (best := asking.settle(group, self.confirm_timeout, confirm, self.check_timeout)):
                    break
            except NoAnswer:  # 另一组有新版本的话照样更新；都没有的话要说出来，不能显示「已是最新」
                failed = True
        self.trace = asking.trace(settled=best is not None or not failed)
        for index, answer in enumerate(asking.answers):
            if answer is best:
                self._active = index
            elif answer.error or not answer.done:  # 卡住的那个不再用
                self._managers.pop(index, None)
        if best is None and failed:
            raise UpdateCheckFailed("；".join(self.trace))
        return best.found if best else None

    def _ask(self, source: UpdateSource, manager) -> tuple[AvailableUpdate | None, str]:
        """问一个地址，在后台线程里运行：（新版本，查到了但不能用时的说明）。"""
        try:
            info = manager.check_for_updates()
        except Exception as exc:  # noqa: BLE001
            if source.trial and "status: 404" in str(exc):  # 还没有发过试用版，不算没连上
                return None, ""
            raise
        found = summarize(info) if info else None
        if found and is_trial(found.version) and not source.trial:  # 放错了地方的试用版，不能发给所有人
            return None, f"是试用版 {found.version}，不装"
        return self._without_deltas(found) if found and self.back_to_stable else found, ""

    @staticmethod
    def _without_deltas(found: AvailableUpdate) -> AvailableUpdate:
        """只用完整包：增量包是和上一个正式版比着做的，装在试用版上会拼错。"""
        import velopack

        target = _asset(found.info)
        info = velopack.UpdateInfo(target, [], True)
        return replace(found, download_bytes=int(_attr(target, "Size", "size", default=0) or 0), is_delta=False, info=info)

    def _packages(self) -> Path | None:
        return Path(self._locator.PackagesDir) if self._locator is not None else packages_dir()

    def download(self, update: AvailableUpdate, progress: Callable[[int], None] | None = None) -> None:
        # 完整包先从查到新版本的那个地址下，不行再换别的（试用版和正式版的地址不混用）
        active = self._sources[self._active]
        folders = list(dict.fromkeys(s.folder(update.version) for s in (active, *self._sources) if s.trial is active.trial))
        if update.is_delta:
            try:
                self._velopack_download(update, progress)
                return
            except Exception as exc:  # noqa: BLE001  增量包用不了，它自己下完整包也没下完
                if prefetch_full_package(update, progress, folders, self._packages()) is None:
                    raise
                if isinstance(exc, TimeoutError):  # 卡住的线程还占着更新包目录，这次打开期间装不了
                    raise OSError("完整包已经下好，关掉程序再打开就会装上") from exc
        else:
            # 没有增量包可用：先自己断点续传地下载完整包；失败了再交给 Velopack 自己下
            try:
                prefetch_full_package(update, progress, folders, self._packages())
            except Exception:
                pass
        self._velopack_download(update, progress)
        if self.back_to_stable:
            self.drop_newer_than(update.version)

    def drop_newer_than(self, version: str) -> None:
        """删掉本机更新包目录里比它新的完整包。留着的话，下次打开软件时 Velopack 会自己把它装上，又回到试用版。"""
        folder = self._packages()
        for path in folder.glob("*-full.nupkg") if folder is not None and folder.exists() else ():
            try:
                if version_key(package_version(path.name)) > version_key(version):
                    path.unlink()
            except (OSError, ValueError):
                pass

    def _velopack_download(self, update: AvailableUpdate, progress: Callable[[int], None] | None) -> None:
        beat = [time.monotonic()]

        def on_progress(pct: int) -> None:
            beat[0] = time.monotonic()
            if progress is not None:
                progress(pct)

        manager = self.manager()
        run_limited(lambda: manager.download_updates(update.info, on_progress), self.stall_timeout, lambda: beat[0])

    def apply_and_restart(self, update: AvailableUpdate) -> None:
        """安排程序退出后静默安装并自动重启。

        不直接调 Velopack 的 ``apply_updates_and_restart``：它会在 Qt 事件循环和后台线程还跑着时
        调用 C 运行时的 ``exit(0)``，在 Windows 上容易在卸载 Qt/Python 时卡死或弹出系统报错。
        这里先启动 ``Update.exe`` 等待本进程退出，再由主程序走统一的退出收尾并用 ``os._exit`` 立刻结束。
        """
        self.manager().wait_exit_then_apply_updates(update.info, True, True, None)

    def apply_on_exit(self, update: AvailableUpdate) -> None:
        """程序退出后静默安装，下次打开就是新版本。"""
        self.manager().wait_exit_then_apply_updates(update.info, True, False, None)


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _reject_wrong_page(resp, have: int, size: int) -> None:
    """有些网络会把下载换成一个登录页或者出错页：看类型和大小就知道，不要写进文件里。"""
    headers = getattr(resp, "headers", None) or {}
    length = headers.get("Content-Length", "")
    whole = have + int(length) if length.isdigit() else size
    if "text/html" in headers.get("Content-Type", "") or (size and whole != size and not headers.get("Content-Encoding")):
        raise OSError("拿到的不是更新包")


def prefetch_full_package(
    update: AvailableUpdate,
    progress: Callable[[int], None] | None,
    folders: Sequence[str],
    directory: Path | None,
    session=None,
    sleep: Callable[[float], None] = time.sleep,
) -> Path | None:
    """断点续传地把完整包下载到 packages 目录，按清单里的 SHA-256 校验；成功返回文件路径。

    网络断了会接着已经下好的部分继续（这次没下完，下次打开程序还能接着下）。folders 是放这个版本的几个地址，文件都一样：
    一个地址一点都下不到就换下一个，下到一半换了地址也能接着下。
    """
    asset = _asset(update.info)
    file_name = str(_attr(asset, "FileName", "file_name", default="") or "")
    sha256 = str(_attr(asset, "SHA256", "sha256", default="") or "").lower()
    size = int(_attr(asset, "Size", "size", default=0) or 0)
    if not file_name or not sha256 or directory is None:
        return None
    directory.mkdir(parents=True, exist_ok=True)
    final = directory / file_name
    if final.exists() and _file_sha256(final) == sha256:
        return final
    part = directory / (file_name + ".hexdl")  # Velopack 会清理 *.partial，这里用自己的后缀
    if session is None:
        import requests

        session = requests.Session()
        session.headers["User-Agent"] = USER_AGENT

    last_error: Exception | None = None
    turn = 0
    for attempt in range(DOWNLOAD_ATTEMPTS):
        have = part.stat().st_size if part.exists() else 0
        if size and have >= size:
            break
        got = 0
        try:
            url = f"{folders[turn % len(folders)]}/{file_name}"
            headers = {"Range": f"bytes={have}-"} if have else {}
            with session.get(url, headers=headers, stream=True, timeout=DOWNLOAD_TIMEOUT) as resp:
                status = getattr(resp, "status_code", 200)
                if status == 416:  # 已经下完
                    break
                if status not in (200, 206):
                    raise OSError(f"HTTP {status}")
                if status == 200:
                    have = 0
                _reject_wrong_page(resp, have, size)
                with open(part, "ab" if have else "wb") as f:
                    for chunk in resp.iter_content(CHUNK):
                        if not chunk:
                            continue
                        f.write(chunk)
                        got += len(chunk)
                        if progress and size:
                            progress(min(99, int((have + got) * 100 / size)))
            if not size or have + got >= size:
                break
            raise OSError("下到一半断了")
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            if not got:  # 一点都没下到就换个地址；下到一半断的接着用原来的
                turn += 1
            if got or turn % len(folders) == 0:  # 还有没试过的地址就马上试，不用等
                sleep(min(30.0, 2.0 * (attempt + 1)))
    if not part.exists() or (size and part.stat().st_size < size):
        raise OSError(f"完整包没有下完：{last_error}")
    if _file_sha256(part) != sha256:
        part.unlink(missing_ok=True)
        raise OSError("完整包校验失败，已删除，下次重新下载")
    os.replace(part, final)
    return final
