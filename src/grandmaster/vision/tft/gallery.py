"""云顶 3D 弈子 Few-shot 视觉样本库：按赛季存储紧凑特征、均值去背景检索、防污染入库。

只依赖 ``numpy``（未安装时安全退化为空库），不依赖 Qt、不联网。
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from grandmaster.vision.tft.embedder import EMBED_DIM, FG_PATCHES, UnitFeature

CONFIDENT_SCORE = 0.52  # 实测 92 槽位零泄漏基准下，高置信放行精确率 100%
CONFIDENT_GAP = 0.06  # Top-1 至少领先 Top-2 这么多才视为确信，否则在界面标黄提示
STRONG_GAP_SCORE = 0.44  # 1-Shot 早期样本库绝对分略低，但大幅领先第二名时同样零误报
STRONG_GAP = 0.13
DUPLICATE_SIM = 0.96  # 同弈子过于雷同的帧不重复占用名额
MAX_SAMPLES_PER_UNIT = 8
GLOBAL_WEIGHT = 0.55
CHAMFER_WEIGHT = 0.45
SOURCE_PRIORITY = {"manual": 3, "video": 2, "panel": 1, "bundled": 0}


@dataclass(frozen=True)
class VisualMatch:
    """单个槽位的视觉检索结果。"""

    candidates: tuple[tuple[str, float], ...] = ()  # 按相似度降序的 (unit_id, score)
    score: float = 0.0
    gap: float = 0.0
    confident: bool = False


def _l2norm(arr, axis: int = -1):
    import numpy as np

    return arr / (np.linalg.norm(arr, axis=axis, keepdims=True) + 1e-8)


class UnitGallery:
    """按赛季维护的 3D 弈子特征库，支持叠加只读底库与用户本地增量库。"""

    def __init__(self) -> None:
        self._unit_ids: list[str] = []
        self._sources: list[str] = []
        self._cls: list = []
        self._fg: list = []
        self._patches: list = []
        self._dirty = True
        self._cache = None  # (cls_f32, fg_f32, patches_f32, mu_cls, mu_fg, mu_p, g_vecs, g_patches_norm)

    def __len__(self) -> int:
        return len(self._unit_ids)

    def stats(self) -> tuple[int, int]:
        """返回 ``(已学弈子种数, 总样本条数)``。"""
        return len(set(self._unit_ids)), len(self._unit_ids)

    def unit_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for uid in self._unit_ids:
            counts[uid] = counts.get(uid, 0) + 1
        return counts

    # ------------------------------------------------------------------ 持久化
    @classmethod
    def load(cls, user_path: Path | None = None, base_path: Path | None = None) -> UnitGallery:
        """先读只读内置底库（如有），再叠加载入用户本地样本库。"""
        gal = cls()
        for path, default_src in ((base_path, "bundled"), (user_path, "manual")):
            if path is not None and path.is_file():
                gal._load_file(path, default_src)
        return gal

    def _load_file(self, path: Path, default_src: str) -> None:
        try:
            import numpy as np
        except ImportError:
            return
        try:
            with np.load(path, allow_pickle=False) as data:
                uids = [str(x) for x in data["unit_ids"].tolist()]
                srcs = [str(x) for x in data["sources"].tolist()] if "sources" in data else [default_src] * len(uids)
                cls_arr = data["cls"].astype(np.float16)
                fg_arr = data["fg"].astype(np.float16)
                p_arr = data["patches"].astype(np.float16)
        except (OSError, KeyError, ValueError):
            return
        for uid, src, cv, fv, pv in zip(uids, srcs, cls_arr, fg_arr, p_arr):
            if cv.shape == (EMBED_DIM,) and fv.shape == (EMBED_DIM,) and pv.shape == (FG_PATCHES, EMBED_DIM):
                self.add(uid, UnitFeature(cv, fv, pv), source=src)

    def save(self, path: Path, *, exclude_bundled: bool = True) -> bool:
        """把用户侧样本原子写入 ``.npz`` 文件。"""
        try:
            import numpy as np
        except ImportError:
            return False
        keep = [i for i, src in enumerate(self._sources) if not (exclude_bundled and src == "bundled")]
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp.npz")
        if keep:
            uids = np.array([self._unit_ids[i] for i in keep], dtype="<U48")
            srcs = np.array([self._sources[i] for i in keep], dtype="<U12")
            cls_arr = np.stack([self._cls[i] for i in keep], axis=0).astype(np.float16)
            fg_arr = np.stack([self._fg[i] for i in keep], axis=0).astype(np.float16)
            p_arr = np.stack([self._patches[i] for i in keep], axis=0).astype(np.float16)
        else:
            uids = np.empty((0,), dtype="<U48")
            srcs = np.empty((0,), dtype="<U12")
            cls_arr = np.empty((0, EMBED_DIM), dtype=np.float16)
            fg_arr = np.empty((0, EMBED_DIM), dtype=np.float16)
            p_arr = np.empty((0, FG_PATCHES, EMBED_DIM), dtype=np.float16)
        try:
            np.savez_compressed(tmp, unit_ids=uids, sources=srcs, cls=cls_arr, fg=fg_arr, patches=p_arr)
            os.replace(tmp, path)
            return True
        except OSError:
            tmp.unlink(missing_ok=True)
            return False

    # ------------------------------------------------------------------ 入库与去重
    def add(self, unit_id: str, feat: UnitFeature, *, source: str = "manual", max_per_unit: int = MAX_SAMPLES_PER_UNIT) -> bool:
        """加入一条样本：过近重复跳过，超出上限时优先淘汰低优先级/较早样本，人工样本最高优先。"""
        try:
            import numpy as np
        except ImportError:
            return False
        cv = np.asarray(feat.cls_vec, dtype=np.float16)
        fv = np.asarray(feat.fg_vec, dtype=np.float16)
        pv = np.asarray(feat.patches, dtype=np.float16)
        if cv.shape != (EMBED_DIM,) or fv.shape != (EMBED_DIM,) or pv.shape != (FG_PATCHES, EMBED_DIM):
            return False

        same_idxs = [i for i, u in enumerate(self._unit_ids) if u == unit_id]
        new_prio = SOURCE_PRIORITY.get(source, 0)
        q_fg = _l2norm(fv.astype(np.float32))
        for idx in same_idxs:
            sim = float(np.dot(q_fg, _l2norm(self._fg[idx].astype(np.float32))))
            if sim >= DUPLICATE_SIM:
                if new_prio > SOURCE_PRIORITY.get(self._sources[idx], 0):
                    self._sources[idx] = source
                    self._cls[idx], self._fg[idx], self._patches[idx] = cv, fv, pv
                    self._dirty = True
                    return True
                return False

        if len(same_idxs) >= max_per_unit:
            victim = min(same_idxs, key=lambda i: (SOURCE_PRIORITY.get(self._sources[i], 0), i))
            if SOURCE_PRIORITY.get(self._sources[victim], 0) > new_prio:
                return False
            self._sources[victim] = source
            self._cls[victim], self._fg[victim], self._patches[victim] = cv, fv, pv
            self._dirty = True
            return True

        self._unit_ids.append(unit_id)
        self._sources.append(source)
        self._cls.append(cv)
        self._fg.append(fv)
        self._patches.append(pv)
        self._dirty = True
        return True

    def clear_user_samples(self) -> None:
        keep = [i for i, src in enumerate(self._sources) if src == "bundled"]
        self._unit_ids = [self._unit_ids[i] for i in keep]
        self._sources = [self._sources[i] for i in keep]
        self._cls = [self._cls[i] for i in keep]
        self._fg = [self._fg[i] for i in keep]
        self._patches = [self._patches[i] for i in keep]
        self._dirty = True

    # ------------------------------------------------------------------ 检索
    def _prepare(self):
        if not self._dirty and self._cache is not None:
            return self._cache
        import numpy as np

        cls_f = np.stack(self._cls, axis=0).astype(np.float32)
        fg_f = np.stack(self._fg, axis=0).astype(np.float32)
        p_f = np.stack(self._patches, axis=0).astype(np.float32)
        # 至少积累 3 个不同弈子后才开启均值中心化，避免极冷启动时把仅有的 1~2 个弈子特征减成反方向
        use_center = len(set(self._unit_ids)) >= 3
        mu_cls = cls_f.mean(axis=0, keepdims=True) if use_center else np.zeros((1, EMBED_DIM), dtype=np.float32)
        mu_fg = fg_f.mean(axis=0, keepdims=True) if use_center else np.zeros((1, EMBED_DIM), dtype=np.float32)
        mu_p = p_f.mean(axis=(0, 1), keepdims=True) if use_center else np.zeros((1, 1, EMBED_DIM), dtype=np.float32)

        g_vecs = _l2norm(np.concatenate([_l2norm(cls_f - mu_cls), _l2norm(fg_f - mu_fg)], axis=1))
        g_patches = _l2norm(p_f - mu_p, axis=-1)
        self._cache = (mu_cls, mu_fg, mu_p, g_vecs, g_patches, use_center)
        self._dirty = False
        return self._cache

    def match(self, queries: Sequence[UnitFeature | None], *, top_k: int = 5) -> list[VisualMatch]:
        """批量检索每个槽位的 Top-K 弈子与置信度。"""
        if not queries or not self._unit_ids:
            return [VisualMatch() for _ in queries]
        try:
            import numpy as np
        except ImportError:
            return [VisualMatch() for _ in queries]

        mu_cls, mu_fg, mu_p, g_vecs, g_patches, use_center = self._prepare()
        out: list[VisualMatch] = []
        for q in queries:
            if q is None:
                out.append(VisualMatch())
                continue
            qc = np.asarray(q.cls_vec, dtype=np.float32)[None, :]
            qf = np.asarray(q.fg_vec, dtype=np.float32)[None, :]
            qp = _l2norm(np.asarray(q.patches, dtype=np.float32) - mu_p[0], axis=-1)
            q_vec = _l2norm(np.concatenate([_l2norm(qc - mu_cls), _l2norm(qf - mu_fg)], axis=1))[0]

            s_global = g_vecs @ q_vec
            dots = np.einsum("kd,gmd->gkm", qp, g_patches)
            s_chamfer = 0.5 * (dots.max(axis=2).mean(axis=1) + dots.max(axis=1).mean(axis=1))
            scores = GLOBAL_WEIGHT * s_global + CHAMFER_WEIGHT * s_chamfer

            by_unit: dict[str, float] = {}
            for idx, uid in enumerate(self._unit_ids):
                sc = float(scores[idx])
                if uid not in by_unit or sc > by_unit[uid]:
                    by_unit[uid] = sc

            ranked = sorted(by_unit.items(), key=lambda kv: -kv[1])[: max(1, top_k)]
            best_sc = ranked[0][1] if ranked else 0.0
            second_sc = ranked[1][1] if len(ranked) > 1 else 0.0
            gap = best_sc - second_sc
            # 只有均值中心化生效且样本库 >= 3 种弈子时，才按严格标定阈值放行高置信
            confident = bool(
                use_center
                and ((best_sc >= CONFIDENT_SCORE and gap >= CONFIDENT_GAP)
                     or (best_sc >= STRONG_GAP_SCORE and gap >= STRONG_GAP))
            )
            out.append(VisualMatch(tuple(ranked), best_sc, gap, confident))
        return out

    def match_pairs(
        self,
        queries: Sequence[UnitFeature | None],
        flipped: Sequence[UnitFeature | None],
        *,
        top_k: int = 5,
    ) -> list[VisualMatch]:
        """将原图与水平翻转图特征联合检索并按弈子取最大相似度，消除左右朝向差异。"""
        base = self.match(queries, top_k=max(top_k, 8))
        if not flipped or len(flipped) != len(queries):
            return [VisualMatch(m.candidates[:top_k], m.score, m.gap, m.confident) for m in base]
        mir = self.match(flipped, top_k=max(top_k, 8))
        use_center = len(set(self._unit_ids)) >= 3
        out: list[VisualMatch] = []
        for a, b in zip(base, mir):
            merged: dict[str, float] = {}
            for uid, sc in (*a.candidates, *b.candidates):
                if uid not in merged or sc > merged[uid]:
                    merged[uid] = sc
            ranked = sorted(merged.items(), key=lambda kv: -kv[1])[: max(1, top_k)]
            best_sc = ranked[0][1] if ranked else 0.0
            second_sc = ranked[1][1] if len(ranked) > 1 else 0.0
            gap = best_sc - second_sc
            confident = bool(
                use_center
                and ((best_sc >= CONFIDENT_SCORE and gap >= CONFIDENT_GAP)
                     or (best_sc >= STRONG_GAP_SCORE and gap >= STRONG_GAP))
            )
            out.append(VisualMatch(tuple(ranked), best_sc, gap, confident))
        return out
