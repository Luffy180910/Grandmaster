"""云顶棋盘 3D 弈子通用视觉特征提取（DINOv2-small int8 ONNX）。

只依赖可选的 ``onnxruntime`` 与 ``numpy``（以及 Pillow），不依赖 Qt、不联网。
未安装推理引擎或缺少模型文件时 :meth:`BoardEmbedder.available` 返回 False，程序退回到原有推断。

一次前向推理同时产出三个紧凑特征（``float16``）：
- ``cls_vec`` (384)：全局语义表征；
- ``fg_vec`` (384)：利用外圈边框 patch 作为当前格子地板原型、抑制棋盘背景后的前景加权向量；
- ``patches`` (32, 384)：最突出的 32 个前景局部 patch，供检索时做抗位移/抗缩放的 Dense Chamfer 匹配。
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

MODEL_FILE = "dinov2_small_q8.onnx"
MODEL_URL = "https://huggingface.co/Xenova/dinov2-small/resolve/main/onnx/model_quantized.onnx"
MODEL_MIRROR_URL = "https://hf-mirror.com/Xenova/dinov2-small/resolve/main/onnx/model_quantized.onnx"
MODEL_SHA256 = "3afdc8bc63b50558d6e5770f5b799bb82455c2311183a2de43803f343a29d917"  # Xenova/dinov2-small onnx/model_quantized.onnx
INPUT_SIZE = 224
EMBED_DIM = 384
FG_PATCHES = 32
GRID = INPUT_SIZE // 14  # 16×16 spatial patch grid


@dataclass(frozen=True)
class UnitFeature:
    """单个棋盘槽位 3D 裁图的紧凑视觉特征（全部 float16，每条约 26 KB）。"""

    cls_vec: object  # np.ndarray (384,) float16
    fg_vec: object  # np.ndarray (384,) float16
    patches: object  # np.ndarray (FG_PATCHES, 384) float16


def _has_runtime() -> bool:
    try:
        import numpy  # noqa: F401
        import onnxruntime  # noqa: F401

        return True
    except ImportError:
        return False


def resolve_model_path(candidates: Sequence[Path | None] = ()) -> Path | None:
    """按环境变量 → 调用方提供的候选路径顺序查找已就绪的模型文件。"""
    env = os.environ.get("GRANDMASTER_TFT_VISION_MODEL")
    paths = [Path(env)] if env else []
    paths.extend(p for p in candidates if p is not None)
    for path in paths:
        if path.is_file() and path.stat().st_size > 1_000_000:
            return path
    return None


class BoardEmbedder:
    """懒加载的 DINOv2-small ONNX 编码器；同一实例在后台线程复用，避免重复建会话。"""

    def __init__(self, model_path: Path | None = None, *, threads: int = 4) -> None:
        self.model_path = model_path
        self._threads = max(1, threads)
        self._session = None
        self._input_name = ""
        self._masks = None  # (border_mask, center_gauss, mean, std)

    def available(self) -> bool:
        return self.model_path is not None and self.model_path.is_file() and _has_runtime()

    def _ensure_ready(self) -> bool:
        if self._session is not None:
            return True
        if not self.available():
            return False
        import numpy as np
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = self._threads
        opts.inter_op_num_threads = 1
        self._session = ort.InferenceSession(str(self.model_path), sess_options=opts, providers=["CPUExecutionProvider"])
        self._input_name = self._session.get_inputs()[0].name
        yy, xx = np.mgrid[0:GRID, 0:GRID]
        border_mask = ((yy == 0) | (yy == GRID - 1) | (xx == 0) | (xx == GRID - 1)).reshape(-1)
        center_gauss = np.exp(-(((yy - (GRID - 1) / 2.0) / 4.2) ** 2 + ((xx - (GRID - 1) / 2.0) / 3.8) ** 2)).reshape(-1).astype(np.float32)
        mean = np.array([0.485, 0.456, 0.406], dtype=np.float32).reshape(3, 1, 1)
        std = np.array([0.229, 0.224, 0.225], dtype=np.float32).reshape(3, 1, 1)
        self._masks = (border_mask, center_gauss, mean, std)
        return True

    def embed(self, images: Sequence[object]) -> list[UnitFeature | None]:
        """批量提取多张棋子裁图的视觉特征；``None`` 占位原样返回 ``None``。"""
        if not images:
            return []
        valid_idx = [i for i, im in enumerate(images) if im is not None]
        if not valid_idx or not self._ensure_ready():
            return [None] * len(images)

        import numpy as np
        from PIL import Image

        border_mask, center_gauss, mean, std = self._masks
        tensors = []
        for idx in valid_idx:
            im = images[idx].convert("RGB").resize((INPUT_SIZE, INPUT_SIZE), Image.BICUBIC)
            arr = np.asarray(im, dtype=np.float32).transpose(2, 0, 1) / 255.0
            tensors.append((arr - mean) / std)

        batch = np.stack(tensors, axis=0)
        out = self._session.run(None, {self._input_name: batch})[0]  # (B, 1+256, 384)
        cls_all = out[:, 0, :].astype(np.float32)
        patches_all = out[:, 1:, :].astype(np.float32)
        p_norms = patches_all / (np.linalg.norm(patches_all, axis=-1, keepdims=True) + 1e-8)

        results: list[UnitFeature | None] = [None] * len(images)
        for bi, orig_idx in enumerate(valid_idx):
            p_n = p_norms[bi]
            p_raw = patches_all[bi]
            bg_proto = p_n[border_mask].mean(axis=0)
            bg_proto = bg_proto / (np.linalg.norm(bg_proto) + 1e-8)
            bg_sim = p_n @ bg_proto
            fg_score = np.clip(1.0 - bg_sim, 0.0, 2.0)
            fg_w = (fg_score ** 2) * center_gauss
            fg_w = fg_w / (fg_w.sum() + 1e-8)
            fg_vec = (p_raw * fg_w[:, None]).sum(axis=0)
            top_idx = np.argsort(-(fg_score * center_gauss))[:FG_PATCHES]
            results[orig_idx] = UnitFeature(
                cls_vec=cls_all[bi].astype(np.float16),
                fg_vec=fg_vec.astype(np.float16),
                patches=p_raw[top_idx].astype(np.float16),
            )
        return results

    def embed_one(self, image: object) -> UnitFeature | None:
        return self.embed([image])[0] if image is not None else None
