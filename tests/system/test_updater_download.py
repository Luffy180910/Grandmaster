"""完整包的断点续传和校验。"""

import hashlib
from types import SimpleNamespace

import pytest

from grandmaster.system.updater import AvailableUpdate, prefetch_full_package, update_diagnostics

DATA = bytes(range(256)) * 4000  # 约 1 MB


class Resp:
    def __init__(self, status, body, fail_after=None, kind="application/octet-stream"):
        self.status_code, self.body, self.fail_after = status, body, fail_after
        self.headers = {"Content-Type": kind, "Content-Length": str(len(body))}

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
    asset = SimpleNamespace(FileName="Grandmaster-0.9.28-windows-full.nupkg",
                            SHA256=(sha or hashlib.sha256(DATA).hexdigest()).upper(), Size=len(DATA))
    return AvailableUpdate("0.9.28", len(DATA), False, "", SimpleNamespace(TargetFullRelease=asset, DeltasToTarget=[]))


def test_prefetch_resumes_after_disconnects(tmp_path):
    sess = FlakySession()
    progress = []
    path = prefetch_full_package(make_update(), progress.append, ["https://cnb"], tmp_path, sess, lambda s: None)
    assert path.read_bytes() == DATA and path.name.endswith("-full.nupkg")
    assert sess.calls[0] == 0 and len(sess.calls) >= 2 and all(b > a for a, b in zip(sess.calls, sess.calls[1:]))  # 每次都接着已下好的部分
    assert not list(tmp_path.glob("*.hexdl")) and progress and max(progress) <= 99
    # 再来一次：文件已在且校验通过，不再请求
    sess.calls.clear()
    prefetch_full_package(make_update(), None, ["https://cnb"], tmp_path, sess, lambda s: None)
    assert sess.calls == []


def test_prefetch_switches_address(tmp_path):
    """一个地址下不到就马上换下一个；下到一半断了接着用原来的；换了地址也从断的地方接着下。"""
    calls, waits = [], []

    class Session:
        def get(self, url, headers=None, stream=False, timeout=None):
            start = int((headers or {}).get("Range", "bytes=0-").split("=")[1].rstrip("-"))
            calls.append((url.split("/")[2], start > 0))
            answer = {
                1: Resp(404, b"not found"),
                2: Resp(200, DATA, fail_after=300 * 1024),  # GitHub 下到一半断了
                3: Resp(503, b"busy"),
                4: Resp(200, b"<html>login</html>", kind="text/html; charset=utf-8"),  # 换成了登录页
                5: Resp(200, b"x" * 10),  # 大小不对
            }
            return answer.get(len(calls)) or Resp(206, DATA[start:])

    path = prefetch_full_package(make_update(), None, ["https://cnb/v1", "https://github/v1"], tmp_path, Session(), waits.append)
    assert path.read_bytes() == DATA
    assert calls == [("cnb", False), ("github", False), ("github", True), ("cnb", True), ("github", True), ("cnb", True)]
    assert len(waits) == 3  # 第 2、3、5 次以后：下到一半断了，或者两个地址都试过一遍了；还有没试过的地址就不等


def test_prefetch_rejects_bad_checksum(tmp_path):
    class Good(FlakySession):
        def get(self, url, headers=None, stream=False, timeout=None):
            return Resp(200, DATA)

    with pytest.raises(OSError):
        prefetch_full_package(make_update(sha="00" * 32), None, ["https://cnb"], tmp_path, Good(), lambda s: None)
    assert not list(tmp_path.iterdir())  # 坏文件已删除


def test_update_diagnostics_when_not_installed():
    text = update_diagnostics({"state": "error", "text": "下载更新失败：超时"}, ["国内（CNB）：没查成（超时）", "GitHub：没有新版本"])
    assert "不能自动更新" in text and "下载更新失败" in text and "国内（CNB）：没查成（超时）；GitHub" in text
