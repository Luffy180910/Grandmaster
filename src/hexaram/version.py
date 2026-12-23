"""程序版本号。发布时 CI 会写入 hexaram/_build.py（版本号格式：主.次.数据期数，例如 0.5.28）。"""

from __future__ import annotations

from hexaram import __version__


def built_at() -> float:
    """打包的时间（Unix 秒），源码运行时是 0。包里的数据就是那时下载的。"""
    try:
        from hexaram._build import BUILT_AT  # type: ignore[import-not-found]

        return float(BUILT_AT)
    except ImportError:
        return 0.0


def app_version() -> str:
    try:
        from hexaram._build import BUILD_VERSION  # type: ignore[import-not-found]

        return str(BUILD_VERSION)
    except ImportError:
        return __version__
