"""云顶 3D 弈子 Few-shot 样本库与编码器测试：去重、优先级淘汰、持久化、均值去背景检索与无模型降级。"""

from __future__ import annotations

import pytest

from grandmaster.vision.tft.embedder import EMBED_DIM, FG_PATCHES, BoardEmbedder, UnitFeature
from grandmaster.vision.tft.gallery import UnitGallery


def _fake_feature(seed: int, noise: float = 0.0) -> UnitFeature:
    np = pytest.importorskip("numpy")
    rng = np.random.default_rng(seed)
    base = rng.standard_normal(EMBED_DIM).astype(np.float32)
    cls_v = base + noise * rng.standard_normal(EMBED_DIM).astype(np.float32)
    fg_v = base * 0.8 + 0.2 * rng.standard_normal(EMBED_DIM).astype(np.float32)
    patches = base[None, :] + 0.3 * rng.standard_normal((FG_PATCHES, EMBED_DIM)).astype(np.float32)
    if noise > 0:
        patches += noise * rng.standard_normal((FG_PATCHES, EMBED_DIM)).astype(np.float32)
    return UnitFeature(cls_v.astype(np.float16), fg_v.astype(np.float16), patches.astype(np.float16))


def test_embedder_gracefully_unavailable_without_model(tmp_path):
    emb = BoardEmbedder(tmp_path / "missing.onnx")
    assert emb.available() is False
    assert emb.embed([None]) == [None]


def test_gallery_match_dedup_priority_and_persistence(tmp_path):
    pytest.importorskip("numpy")
    gal = UnitGallery()
    for uid, seed in (("U1", 10), ("U2", 20), ("U3", 30), ("U4", 40)):
        assert gal.add(uid, _fake_feature(seed), source="panel") is True

    # 几乎相同的重复样本不重复占名额，但更高优先级（manual）可原地升级
    assert gal.add("U1", _fake_feature(10), source="panel") is False
    assert gal.add("U1", _fake_feature(10), source="manual") is True
    assert gal.stats() == (4, 4)

    # 清晰匹配命中高置信，随机未知向量被低置信拦截（标黄）
    m_hit, m_unknown = gal.match([_fake_feature(20, noise=0.05), _fake_feature(999)], top_k=3)
    assert m_hit.candidates[0][0] == "U2" and m_hit.confident is True
    assert m_unknown.confident is False

    # 超过上限时优先淘汰自动样本，绝不覆盖人工黄金样本
    for k in range(3):
        gal.add("U1", _fake_feature(100 + k), source="manual", max_per_unit=3)
    assert gal.add("U1", _fake_feature(200), source="panel", max_per_unit=3) is False

    # 保存 + 重载 + 只读底库叠加
    base_path = tmp_path / "base.npz"
    user_path = tmp_path / "user.npz"
    base = UnitGallery()
    base.add("U_BASE", _fake_feature(77), source="bundled")
    assert base.save(base_path, exclude_bundled=False) is True
    assert gal.save(user_path) is True

    reloaded = UnitGallery.load(user_path, base_path)
    units_n, total_n = reloaded.stats()
    assert units_n == 5 and total_n == len(gal) + 1
    assert reloaded.match([_fake_feature(77, noise=0.02)], top_k=1)[0].candidates[0][0] == "U_BASE"
