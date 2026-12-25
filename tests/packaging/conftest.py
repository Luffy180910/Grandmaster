import subprocess

import pytest

from tests.packaging.fakes import CNB_TOKEN, GITHUB_TOKEN, ROOT, World, serve


@pytest.fixture
def world(tmp_path, monkeypatch):
    """发布脚本看到的 GitHub 和 CNB，都在本机。"""
    monkeypatch.syspath_prepend(str(ROOT / "packaging"))
    import mirror_cnb as m
    import trial_line as t

    w, servers = World(), []
    for key, answer in (("github", w.answer_github), ("api", w.answer_cnb), ("cos", w.answer_storage), ("web", w.answer_web)):
        server, w.base[key] = serve(answer)
        servers.append(server)
    w.web = f"{w.base['web']}/{m.CNB_REPO}/-/releases"
    w.git = tmp_path / "cnb.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(w.git)], check=True)
    for name, value in (("GITHUB_API", w.base["github"]), ("CNB_API", w.base["api"]), ("CNB_RELEASES", w.web),
                        ("CNB_GIT", str(w.git)), ("WAITS", (0, 0)), ("SETTLE", (0, 0)), ("OLD_TARGETS", ())):
        monkeypatch.setattr(m, name, value)
    monkeypatch.setattr(t, "GITHUB_API", w.base["github"])
    monkeypatch.setattr(t, "GITHUB_UPLOADS", w.base["github"])
    monkeypatch.setenv("CNB_TOKEN", CNB_TOKEN)
    monkeypatch.setenv("GH_TOKEN", GITHUB_TOKEN)
    yield w
    for server in servers:
        server.shutdown()
