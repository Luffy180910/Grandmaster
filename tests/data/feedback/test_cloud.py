"""传到自己的私有仓库：公开的不传，令牌只给 CNB。"""

import json
from urllib.parse import urlsplit

import pytest
import requests

from grandmaster.data.feedback.cloud import Cloud, CloudError

REPO, TOKEN = "me/feedback", "secret-token"


class Answer:
    def __init__(self, status: int, body=None) -> None:
        self.status_code = status
        self.content = body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else b""
        self.text = self.content.decode("utf-8", "replace")

    def json(self):
        return json.loads(self.content)


class FakeCnb:
    """记下每个请求，像 CNB 那样回答。"""

    def __init__(self, git: int = 401) -> None:
        self.headers: dict = {}
        self.git, self.asked, self.releases, self.files = git, [], {}, {}
        self.verify = "/me/feedback/-/releases/r1/asset-upload-confirmation/t/a.zip"
        self.upload_url = "https://storage.example/put?sign=1"

    def request(self, method, url, json=None, headers=None, data=None, timeout=None):
        assert timeout, "联网一定要有超时"
        self.asked.append((method, url, headers or {}))
        path = urlsplit(url).path
        if path.endswith("/info/refs"):
            return Answer(self.git)
        if urlsplit(url).netloc == "storage.example":
            self.files["a.zip"] = data.read()
            return Answer(200)
        if "/releases/tags/" in path:
            found = self.releases.get(path.rsplit("/", 1)[1])
            return Answer(200, found) if found else Answer(404)
        if method == "POST" and path.endswith("/releases"):
            self.releases[json["tag_name"]] = {"id": "r1", **json}
            return Answer(201, self.releases[json["tag_name"]])
        if method == "PATCH":
            next(iter(self.releases.values())).update(json)
            return Answer(200)
        if path.endswith("/asset-upload-url"):
            return Answer(200, {"upload_url": self.upload_url, "verify_url": self.verify})
        return Answer(200)


@pytest.fixture()
def package(tmp_path):
    path = tmp_path / "a.zip"
    path.write_bytes(b"zip")
    return path


def test_upload(package):
    cnb = FakeCnb()
    Cloud(REPO, TOKEN, cnb).upload("20261226-1", "标题", "正文", package)
    release = cnb.releases["20261226-1"]
    assert (release["name"], release["body"], release["make_latest"]) == ("标题", "正文", "false") and cnb.files == {"a.zip": b"zip"}
    assert cnb.asked[-1][:2] == ("POST", f"https://api.cnb.cool{cnb.verify}?ttl=0")
    for _method, url, headers in cnb.asked:  # 令牌只给 CNB 的接口，不给对象存储，查公开不公开时也不带
        assert ("Authorization" in headers) == (urlsplit(url).netloc == "api.cnb.cool"), url
    Cloud(REPO, TOKEN, cnb).upload("20261226-1", "改过的", "正文", package)
    assert len(cnb.releases) == 1 and cnb.releases["20261226-1"]["name"] == "改过的"


@pytest.mark.parametrize("status, why", [(200, "公开"), (500, "没能确认"), (302, "没能确认")])
def test_never_uploads_unless_surely_private(package, status, why):
    cnb = FakeCnb(git=status)
    with pytest.raises(CloudError, match=why):
        Cloud(REPO, TOKEN, cnb).upload("t", "标题", "正文", package)
    assert len(cnb.asked) == 1 and not cnb.files


def test_token_never_leaves_cnb(package):
    cnb = FakeCnb()
    cnb.verify = "https://evil.example/confirm"
    with pytest.raises(CloudError, match="evil.example"):
        Cloud(REPO, TOKEN, cnb).upload("t", "标题", "正文", package)
    assert not any("evil" in url for _m, url, _h in cnb.asked)


def test_problems_are_readable(package):
    for repo, token in (("", TOKEN), ("feedback", TOKEN), (REPO, " ")):
        with pytest.raises(CloudError, match="填好"):
            Cloud(repo, token, FakeCnb())

    class Offline(FakeCnb):
        def request(self, *args, **kwargs):
            raise requests.ConnectionError("x")

    with pytest.raises(CloudError, match="连不上 CNB"):
        Cloud(REPO, TOKEN, Offline()).upload("t", "标题", "正文", package)

    class Refused(FakeCnb):
        def request(self, method, url, **more):
            return Answer(401)

    with pytest.raises(CloudError, match="不认这个令牌"):
        Cloud(REPO, TOKEN, Refused()).upload("t", "标题", "正文", package)
