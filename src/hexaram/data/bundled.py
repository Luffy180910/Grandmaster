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


def bundled_seq(root: Path) -> int | None:
    try:
        seq = json.loads((root / "latest.json").read_text(encoding="utf-8-sig")).get("seq")
        return int(seq) if seq is not None else None
    except (OSError, ValueError, TypeError):
        return None
