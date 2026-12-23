"""更新从哪里下：先查国内的 CNB（腾讯的代码托管），不行再查 GitHub。

两边的文件一模一样：新版本先发到 GitHub，再由 ``packaging/mirror_cnb.py`` 同步到 CNB。这里只有地址，同步脚本也从这里读。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

GITHUB_REPO = "Luffy180910/hex-aram-assistant"
CNB_REPO = "Luffy180910/hex-aram-assistant"  # CNB 上的「组织/仓库」，名字取得和 GitHub 一样
GITHUB_RELEASES = f"https://github.com/{GITHUB_REPO}/releases"
CNB_RELEASES = f"https://cnb.cool/{CNB_REPO}/-/releases"


@dataclass(frozen=True)
class UpdateSource:
    name: str
    releases: str  # 发布页地址；单个文件在 <发布页>/download/v<版本>/<文件名>
    make: Callable  # velopack 模块 → 它的更新源
    mirror: bool = False  # 是同步过去的，可能慢一步：它说没有新版本时，还要再问一下 GitHub


SOURCES = (
    # 清单是同步时合并过的，有最近十个版本的增量包，隔几个版本没更新也能用
    UpdateSource("国内（CNB）", CNB_RELEASES, lambda v: v.HttpSource(CNB_RELEASES + "/latest/download"), mirror=True),
    # 接口也能看到最近十个版本，但不登录每小时每个 IP 只能查 60 次
    UpdateSource("GitHub 接口", GITHUB_RELEASES, lambda v: v.GithubSource(f"https://github.com/{GITHUB_REPO}", None, False)),
    # 直接下载地址只看得到最新一版，但没有次数限制
    UpdateSource("GitHub", GITHUB_RELEASES, lambda v: v.HttpSource(GITHUB_RELEASES + "/latest/download")),
)
