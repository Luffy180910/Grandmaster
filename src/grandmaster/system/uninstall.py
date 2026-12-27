"""卸载。真正动手的是安装目录里的 Update.exe（Velopack 带的），和在 Windows 设置的「应用」里点卸载是同一条路。

它先关掉程序，再带着 ``--veloapp-uninstall`` 运行一次程序（``packaging/launcher.py`` 接住，调 :func:`clean_up`），
最后删掉快捷方式和整个安装目录。设置、战绩和对局记录在安装目录外面，默认留着，重新装上还能接着用；玩家选了
一起删，就用环境变量告诉那一次运行。

免安装版不能这样卸载：Update.exe 会把程序所在的整个文件夹删掉，玩家可能就解压在桌面上，或者里面还放着别的东西。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time

from grandmaster.config import own_dirs
from grandmaster.system.updater import install_root

SETUP, PORTABLE = "setup", "portable"
REMOVE_DATA = "GRANDMASTER_REMOVE_DATA"
TRIES, WAIT = 5, 0.3  # 程序刚关掉时，文件可能还被杀毒软件占着，隔一会儿再删


def how_installed() -> str:
    """安装版、免安装版，或者空的：从源码运行，没有东西可卸载。"""
    root = install_root()
    if root is None:
        return ""
    if (root / ".portable").exists():
        return PORTABLE
    return SETUP if (root / "Update.exe").is_file() else ""


def start(remove_data: bool) -> bool:
    """开始卸载，返回开始了没有。最后一步才调，调完马上退出：它会把还开着的程序直接关掉。"""
    if how_installed() != SETUP:
        return False
    root = install_root()
    env = {k: v for k, v in os.environ.items() if k != REMOVE_DATA}
    if remove_data:
        env[REMOVE_DATA] = "1"
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.kernel32.SetDllDirectoryW(None)  # 不然它可能用上安装目录里的 DLL，占着就删不掉
    try:
        subprocess.Popen([str(root / "Update.exe"), "--uninstall"], env=env, cwd=root.parent)  # 停在安装目录里也会删不掉
    except OSError:
        return False
    return True


def clean_up() -> None:
    """卸载过程中运行的那一次：玩家选了一起删，才删设置和记录。从 Windows 设置里卸载时没有选过，都留着。"""
    if os.environ.get(REMOVE_DATA) != "1":
        return
    for folder in own_dirs():
        for _ in range(TRIES):
            shutil.rmtree(folder, ignore_errors=True)
            if not folder.exists():
                break
            time.sleep(WAIT)
