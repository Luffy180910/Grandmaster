"""更新从哪里下：先查国内的 CNB（腾讯的代码托管），不行再查 GitHub。

两边的文件一模一样：新版本先发到 GitHub，再由 ``packaging/mirror_cnb.py`` 同步到 CNB。这里只有地址和文件名，打包的脚本也从这里读。

试用版另外放在一个标成「预发布」的 Release 里（``packaging/trial_line.py``），只有打开了开关的人才会去那里查。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

from grandmaster.version import TRIAL_MARK

GITHUB_REPO = "Luffy180910/Grandmaster"
CNB_REPO = "Luffy180910/Grandmaster"  # CNB 上的「组织/仓库」，名字取得和 GitHub 一样
# 改名前的 CNB 仓库，写在这里的同步脚本也传一份。v0.28 及以前的软件只认 Luffy180910/hex-aram-assistant，
# 作者 2026-12-24 说只有自己用，不用再传
CNB_OLD_REPOS: tuple[str, ...] = ()
GITHUB_RELEASES = f"https://github.com/{GITHUB_REPO}/releases"
CNB_RELEASES = f"https://cnb.cool/{CNB_REPO}/-/releases"
# 安装包的「频道」，发布的每个文件名里都带着它（Grandmaster-windows-Setup.exe、releases.windows.json）。
# 改名前用的是默认的 win：旧版软件（程序 ID HaidouAssistant）只认 releases.win.json，换一个就不会把新程序 ID 的包错装到旧版上
CHANNEL = "windows"
TRIAL_TAG = "trial-build"  # 试用版的 Release 用的标签，每次都放在同一个里面
# 更新包的文件名：版本号后面是频道。改名以前的没有这一段，因为默认的 win 不写进更新包的名字
PACKAGE_NAME = re.compile(rf"-(\d+(?:\.\d+)+(?:{re.escape(TRIAL_MARK)}\d+)?)(?:-[a-z]+)?-(?:full|delta)\.nupkg$")


def package_version(name: str) -> str:
    """更新包是哪个版本的：Grandmaster-0.30.30-trial.131-windows-full.nupkg → 0.30.30-trial.131。看不出来时抛 ``ValueError``。"""
    found = PACKAGE_NAME.search(name)
    if not found:
        raise ValueError(f"看不出是哪个版本的更新包：{name}")
    return found[1]


@dataclass(frozen=True)
class UpdateSource:
    name: str
    releases: str  # 发布页地址
    make: Callable  # velopack 模块 → 它的更新源
    mirror: bool = False  # 是同步过去的，可能慢一步：它说没有新版本时，还要再问一下 GitHub
    trial: bool = False  # 放试用版的地址

    def folder(self, version: str) -> str:
        """这个版本的文件放在哪里，后面接上 /文件名 就能下载。"""
        return f"{self.releases}/download/{TRIAL_TAG if self.trial else 'v' + version}"


SOURCES = (
    # 清单是同步时合并过的，有最近十个版本的增量包，隔几个版本没更新也能用
    UpdateSource("国内（CNB）", CNB_RELEASES, lambda v: v.HttpSource(CNB_RELEASES + "/latest/download"), mirror=True),
    # 接口也能看到最近十个版本，但不登录每小时每个 IP 只能查 60 次
    UpdateSource("GitHub 接口", GITHUB_RELEASES, lambda v: v.GithubSource(f"https://github.com/{GITHUB_REPO}", None, False)),
    # 直接下载地址只看得到最新一版，但没有次数限制
    UpdateSource("GitHub", GITHUB_RELEASES, lambda v: v.HttpSource(GITHUB_RELEASES + "/latest/download")),
)
TRIAL_SOURCES = tuple(
    UpdateSource(f"试用版，{name}", releases, lambda v, url=f"{releases}/download/{TRIAL_TAG}": v.HttpSource(url), mirror, trial=True)
    for name, releases, mirror in (("国内（CNB）", CNB_RELEASES, True), ("GitHub", GITHUB_RELEASES, False))
)
