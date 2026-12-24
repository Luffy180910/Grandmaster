"""程序版本号，发布时 CI 会写进 hexaram/_build.py。

正式版是 主.次.数据期数，例如 0.21.30；试用版在后面加上第几次运行，例如 0.22.30-trial.131，比已经发布的都新、比下一个正式版旧。
怎么算出来的见 ``packaging/release_plan.py``。
"""

from __future__ import annotations

import sys

TRIAL_MARK = "-trial."
FROM_SOURCE = "源码"


def built_at() -> float:
    """打包的时间（Unix 秒），源码运行时是 0。包里的数据就是那时下载的。"""
    try:
        from hexaram._build import BUILT_AT  # type: ignore[import-not-found]

        return float(BUILT_AT)
    except ImportError:
        return 0.0


def app_version() -> str:
    """现在运行的版本；从源码运行时没有版本号，返回「源码」。"""
    try:
        from hexaram._build import BUILD_VERSION  # type: ignore[import-not-found]

        return str(BUILD_VERSION)
    except ImportError:
        return FROM_SOURCE


def is_trial(version: str | None = None) -> bool:
    return TRIAL_MARK in (app_version() if version is None else version)


def for_testing() -> bool:
    """只给作者试的东西能不能出现：试用版，或者从源码运行。"""
    return is_trial() or app_version() == FROM_SOURCE


def version_text() -> str:
    """侧栏上的短写法：v0.21.30、试用 131、源码运行。"""
    version = app_version()
    if version == FROM_SOURCE:
        return "源码运行"
    return f"试用 {version.partition(TRIAL_MARK)[2]}" if is_trial(version) else f"v{version}"


def version_key(version: str) -> tuple[int, ...]:
    """用来比新旧：0.9 比 0.10 旧，试用版比同一个号的正式版旧。不是版本号时抛 ``ValueError``。"""
    main, _, trial = version.partition(TRIAL_MARK)
    return (*(int(x) for x in main.split(".")), int(trial) if trial else sys.maxsize)
