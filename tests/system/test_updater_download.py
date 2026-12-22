"""完整包的断点续传和校验。"""

import hashlib
from types import SimpleNamespace

import pytest

from hexaram.system.updater import AvailableUpdate, prefetch_full_package, update_diagnostics

DATA = bytes(range(256)) * 4000  # 约 1 MB


class Resp:
    def __init__(self, status, body, fail_after=None):
        self.status_code, self.body, self.fail_after = status, body, fail_after

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def iter_content(self, n):
        sent = 0
        for i in range(0, len(self.body), n):
            if self.fail_after is not None and sent >= self.fail_after:
                raise ConnectionError("断线了")
            chunk = self.body[i:i + n]
            sent += len(chunk)
            yield chunk


class FlakySession:
    """前两次请求下到一半就断，之后按 Range 续传。"""

    def __init__(self):
        self.calls = []

    def get(self, url, headers=None, stream=False, timeout=None):
        start = 0
        if headers and "Range" in headers:
            start = int(headers["Range"].split("=")[1].rstrip("-"))
        self.calls.append(start)
        body = DATA[start:]
        if len(self.calls) <= 2:
            return Resp(206 if start else 200, body, fail_after=300 * 1024)
        return Resp(206 if start else 200, body)


def make_update(sha=None):
    asset = SimpleNamespace(FileName="HaidouAssistant-0.9.28-full.nupkg",
                            SHA256=(sha or hashlib.sha256(DATA).hexdigest()).upper(), Size=len(DATA))
    return AvailableUpdate("0.9.28", len(DATA), False, "", SimpleNamespace(TargetFullRelease=asset, DeltasToTarget=[]))


def test_prefetch_resumes_after_disconnects(tmp_path):
    sess = FlakySession()
    progress = []
    path = prefetch_full_package(make_update(), progress.append, session=sess, directory=tmp_path, sleep=lambda s: None)
    assert path.read_bytes() == DATA and path.name.endswith("-full.nupkg")
    assert sess.calls[0] == 0 and len(sess.calls) >= 2 and all(b > a for a, b in zip(sess.calls, sess.calls[1:]))  # 每次都接着已下好的部分
    assert not list(tmp_path.glob("*.hexdl")) and progress and max(progress) <= 99
    # 再来一次：文件已在且校验通过，不再请求
    sess.calls.clear()
    prefetch_full_package(make_update(), session=sess, directory=tmp_path, sleep=lambda s: None)
    assert sess.calls == []


def test_prefetch_rejects_bad_checksum(tmp_path):
    class Good(FlakySession):
        def get(self, url, headers=None, stream=False, timeout=None):
            return Resp(200, DATA)

    with pytest.raises(OSError):
        prefetch_full_package(make_update(sha="00" * 32), session=Good(), directory=tmp_path, sleep=lambda s: None)
    assert not list(tmp_path.iterdir())  # 坏文件已删除


def test_update_diagnostics_when_not_installed():
    text = update_diagnostics({"state": "error", "text": "下载更新失败：超时"})
    assert "不能自动更新" in text and "下载更新失败" in text
