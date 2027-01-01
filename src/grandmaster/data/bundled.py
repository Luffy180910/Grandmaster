"""安装包自带的数据，在 ``data/`` 目录里，启动时直接读，不依赖网络。

发布时 GitHub Actions 会把当时最新的放进去：

- 大乱斗的对局数据，结构与 aramhex-data 仓库相同（``latest.json`` + ``patches/<版本>/<规则>/...``）；
- ``augment_texts.json``：大乱斗海克斯的说明；
- ``tft/``：云顶的资料和统计；
- ``icons/``：两个模式的图标。

用户自己联网更新过、比自带的新时，用更新过的。
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
AUGMENT_TEXTS = "augment_texts.json"


def bundled_data_root() -> Path | None:
    candidates: list[Path] = []
    env = os.environ.get("GRANDMASTER_BUNDLED_DATA")
    if env:
        candidates.append(Path(env))
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "data")
    candidates.append(REPO_ROOT / "bundled-data")  # 源码运行时可以手动放一份
    for c in candidates:
        if (c / "latest.json").exists() or (c / "stats.zip").is_file() or (c / "aramkit" / "stats.zip").is_file():
            return c
    return None


def bundled_manifest(root: Path) -> dict:
    try:
        return json.loads((root / "latest.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}


def bundled_dataset_dir(root: Path) -> Path | None:
    """自带数据里最新一期的数据目录（直接读取，不复制）；优先使用 ARAMKit 数据包。"""
    if (root / "aramkit" / "stats.zip").is_file():
        return root / "aramkit"
    if (root / "stats.zip").is_file():
        return root
    path = bundled_manifest(root).get("path")
    if not path:
        return None
    d = root / path
    return d if (d / "heroes.json").exists() else None


def bundled_augment_texts() -> dict:
    """自带的海克斯说明：``{"patch": 版本, "texts": {编号: 说明}}``，没有时是空的。"""
    root = bundled_data_root()
    try:
        return json.loads((root / AUGMENT_TEXTS).read_text(encoding="utf-8")) if root is not None else {}
    except (OSError, ValueError):
        return {}


def bundled_icons_dir() -> Path | None:
    return _bundled("icons")


def bundled_tft_dir() -> Path | None:
    """自带的云顶资料和统计，目录结构和程序自己下载的缓存一样。"""
    return _bundled("tft")


def bundled_tft_vision_model() -> Path | None:
    """安装包自带的云顶棋盘视觉特征模型（ONNX），没有时返回 None。"""
    tft = bundled_tft_dir()
    if tft is None:
        return None
    path = tft / "models" / "dinov2_small_q8.onnx"
    return path if path.is_file() else None


def bundled_tft_gallery(set_no: int | None) -> Path | None:
    """安装包自带或源码内置的同赛季棋盘 3D 样本底库（纯数值特征向量，不含任何截图或玩家名）。"""
    if not set_no:
        return None
    name = f"gallery_s{set_no}.npz"
    tft = bundled_tft_dir()
    if tft is not None:
        path = tft / "vision" / name
        if path.is_file():
            return path
    builtin = Path(__file__).resolve().parent / "tft" / name
    return builtin if builtin.is_file() else None


def _bundled(name: str) -> Path | None:
    root = bundled_data_root()
    return root / name if root is not None and (root / name).is_dir() else None
