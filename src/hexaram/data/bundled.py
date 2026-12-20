"""安装包自带的对局数据。

发布时 GitHub Actions 会把当时最新的 aramhex-data 打进安装包的 ``data/`` 目录
（结构与 aramhex-data 仓库相同：``latest.json`` + ``patches/<版本>/<规则>/...``）。
程序启动时如果本地没有数据，或者自带数据更新，就先导入自带数据，不依赖网络。
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]


def bundled_data_root() -> Path | None:
    candidates: list[Path] = []
    env = os.environ.get("HEXARAM_BUNDLED_DATA")
    if env:
        candidates.append(Path(env))
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "data")
    candidates.append(REPO_ROOT / "bundled-data")  # 源码运行时可以手动放一份
    for c in candidates:
        if (c / "latest.json").exists():
            return c
    return None


def bundled_manifest(root: Path) -> dict:
    try:
        return json.loads((root / "latest.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}


def bundled_seq(root: Path) -> int | None:
    seq = bundled_manifest(root).get("seq")
    try:
        return int(seq) if seq is not None else None
    except (TypeError, ValueError):
        return None


def bundled_dataset_dir(root: Path) -> Path | None:
    """自带数据里最新一期的数据目录（直接读取，不复制）。"""
    path = bundled_manifest(root).get("path")
    if not path:
        return None
    d = root / path
    return d if (d / "heroes.json").exists() else None


def bundled_icons_dir() -> Path | None:
    root = bundled_data_root()
    if root is None:
        return None
    d = root / "icons"
    return d if d.is_dir() else None
