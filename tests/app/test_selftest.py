"""打包后自检的流程。"""

import pytest

pytest.importorskip("PySide6")


def test_selftest_passes_offscreen(qapp, tmp_path, monkeypatch):
    import json

    from hexaram.app.selftest import selftest
    from tests.helpers import make_repo

    root, _, _ = make_repo(tmp_path, seq=5)
    monkeypatch.setenv("HEXARAM_BUNDLED_DATA", str(root))
    log = tmp_path / "selftest.json"
    code = selftest(str(log))
    checks = json.loads(log.read_text(encoding="utf-8"))
    assert "error" not in checks, checks.get("error")
    assert checks["font_kai"] and checks["jpeg_plugin"] and checks["svg"]
    assert all(checks[f"page{i}"] for i in range(4))
    assert checks["dataset"] is False and code == 1  # 夹具英雄不足 100 个，按设计判为失败
