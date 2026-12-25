"""发现英雄联盟客户端（LCU）的本地端口和令牌。

两种方式（与 League Akari、Seraphine 等工具相同）：

1. 读取 ``LeagueClientUx.exe`` 进程的命令行参数 ``--app-port`` 和 ``--remoting-auth-token``。
   国服客户端由 WeGame 以管理员权限启动时，读取命令行可能需要本程序也以管理员身份运行。
2. 读取客户端目录下的 ``lockfile``，格式为 ``进程名:PID:端口:密码:协议``。

这里只读取本机上属于你自己的客户端信息，不读内存、不注入。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

UX_PROCESS_NAMES = ("LeagueClientUx.exe", "LeagueClientUx")
CLIENT_PROCESS_NAMES = ("LeagueClient.exe", "LeagueClient")

# 常见安装位置（国服 WeGame 版和外服版）
COMMON_CLIENT_DIRS = (
    r"C:\WeGameApps\英雄联盟\LeagueClient",
    r"D:\WeGameApps\英雄联盟\LeagueClient",
    r"E:\WeGameApps\英雄联盟\LeagueClient",
    r"C:\Program Files\WeGameApps\英雄联盟\LeagueClient",
    r"D:\Program Files\WeGameApps\英雄联盟\LeagueClient",
    r"C:\英雄联盟\LeagueClient",
    r"D:\英雄联盟\LeagueClient",
    r"C:\Riot Games\League of Legends",
    r"D:\Riot Games\League of Legends",
)


@dataclass(frozen=True)
class LcuCredentials:
    port: int
    token: str
    protocol: str = "https"
    pid: int | None = None
    source: str = ""

    @property
    def base_url(self) -> str:
        return f"{self.protocol}://127.0.0.1:{self.port}"

    @property
    def auth(self) -> tuple[str, str]:
        return ("riot", self.token)


class LcuAccessDenied(RuntimeError):
    """找到了客户端进程，但没有权限读取它的命令行。"""


def parse_cmdline(args: Iterable[str]) -> LcuCredentials | None:
    port: int | None = None
    token: str | None = None
    pid: int | None = None
    args = list(args)
    for i, arg in enumerate(args):
        arg = arg.strip().strip('"')
        key, sep, value = arg.partition("=")
        if not sep and i + 1 < len(args):  # 兼容 "--app-port 1234" 写法
            value = args[i + 1].strip().strip('"')
        if key == "--app-port" and value.isdigit():
            port = int(value)
        elif key == "--remoting-auth-token" and value:
            token = value
        elif key == "--app-pid" and value.isdigit():
            pid = int(value)
    if port and token:
        return LcuCredentials(port=port, token=token, pid=pid, source="cmdline")
    return None


def parse_lockfile(text: str) -> LcuCredentials | None:
    parts = text.strip().split(":")
    if len(parts) < 5:
        return None
    _name, pid, port, password, protocol = parts[:5]
    if not port.isdigit() or not password:
        return None
    return LcuCredentials(
        port=int(port),
        token=password,
        protocol=protocol or "https",
        pid=int(pid) if pid.isdigit() else None,
        source="lockfile",
    )


def read_lockfile(directory: str | Path) -> LcuCredentials | None:
    path = Path(directory) / "lockfile"
    try:
        # 客户端运行时 lockfile 可能被占用，用共享读方式打开
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return parse_lockfile(f.read())
    except OSError:
        return None


def _pid_alive(pid: int | None) -> bool:
    if pid is None:
        return True
    try:
        import psutil

        return psutil.pid_exists(pid)
    except Exception:  # pragma: no cover
        return True


def find_credentials(extra_dirs: Iterable[str | Path] = ()) -> LcuCredentials | None:
    """返回当前运行的客户端凭证；客户端未运行返回 None。

    找到进程但没有权限且 lockfile 也读不到时抛出 :class:`LcuAccessDenied`。
    """
    denied = False
    client_dirs: list[Path] = [Path(d) for d in extra_dirs]
    try:
        import psutil
    except ImportError:  # pragma: no cover
        psutil = None

    if psutil is not None:
        for proc in psutil.process_iter(["name"]):
            name = proc.info.get("name") or ""
            if name not in UX_PROCESS_NAMES and name not in CLIENT_PROCESS_NAMES:
                continue
            try:
                exe = proc.exe()
                if exe:
                    client_dirs.insert(0, Path(exe).parent)
            except (psutil.AccessDenied, psutil.NoSuchProcess, OSError):
                denied = True
            if name in UX_PROCESS_NAMES:
                try:
                    creds = parse_cmdline(proc.cmdline())
                    if creds:
                        return creds
                except (psutil.AccessDenied, psutil.NoSuchProcess, OSError):
                    denied = True

    env_dir = os.environ.get("GRANDMASTER_LEAGUE_DIR")
    if env_dir:
        client_dirs.insert(0, Path(env_dir))
    client_dirs += [Path(d) for d in COMMON_CLIENT_DIRS]

    seen: set[str] = set()
    for d in client_dirs:
        key = str(d).lower()
        if key in seen:
            continue
        seen.add(key)
        creds = read_lockfile(d)
        if creds and _pid_alive(creds.pid):
            return creds

    if denied:
        raise LcuAccessDenied("找到了英雄联盟客户端，但没有权限读取连接信息。请右键以管理员身份运行本程序。")
    return None
