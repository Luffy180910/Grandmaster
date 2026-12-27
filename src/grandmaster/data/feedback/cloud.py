"""把记下的问题传到自己在 CNB（cnb.cool）上的私有仓库，在另一台电脑上取下来看（``tools/get_feedback.py``）。

一个问题一个 Release，附件是压缩包，说明写在正文里：发布脚本传安装包用的就是这几个接口（``packaging/mirror_cnb.py``），
国内连得上。截图里会有别人的名字，所以传之前先不带令牌看一眼仓库，谁都打得开的一律不传。
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote, urljoin, urlsplit

from grandmaster.version import USER_AGENT

WEB, API = "https://cnb.cool", "https://api.cnb.cool"
TIMEOUT, UPLOAD_TIMEOUT = (5, 30), (5, 180)  # 连接、读
PAGE = 100


class CloudError(Exception):
    """没传成、没取下来的原因，写给玩家看。"""


class Cloud:
    def __init__(self, repo: str, token: str, session=None) -> None:
        import requests

        self.repo, self.token = repo.strip().strip("/"), token.strip()
        self.errors = requests.RequestException
        self.session = session or requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT
        if self.repo.count("/") < 1 or not self.token:
            raise CloudError("还没有填好仓库和令牌")

    # ------------------------------------------------------------------ 请求
    def _send(self, method: str, url: str, **more):
        try:
            return self.session.request(method, url, **{"timeout": TIMEOUT, **more})
        except self.errors as exc:
            raise CloudError(f"连不上 CNB（{exc.__class__.__name__}），过一会儿再试") from exc

    def _call(self, method: str, path: str, body: dict | None = None, **more):
        """path 是仓库后面的部分，也可以是 CNB 给的完整地址。GET 找不到时返回 None。"""
        url = path if "://" in path else f"{API}/{self.repo}/-/{path}"
        if urlsplit(url).netloc != urlsplit(API).netloc:
            raise CloudError(f"令牌只能发给 CNB，不能发给 {urlsplit(url).netloc}")
        resp = self._send(method, url, json=body, headers={"Authorization": f"Bearer {self.token}", "Accept": "application/json"}, **more)
        if resp.status_code == 404 and method == "GET":
            return None
        if resp.status_code in (401, 403):
            raise CloudError("CNB 不认这个令牌：过期了、仓库名不对，或者没有代码和 Release 的读写权限")
        if resp.status_code >= 400:
            raise CloudError(f"CNB 返回 HTTP {resp.status_code}：{resp.text[:200]}")
        return resp

    def _json(self, method: str, path: str, body: dict | None = None):
        resp = self._call(method, path, body)
        try:
            return resp.json() if resp is not None and resp.content.strip() else None
        except ValueError as exc:
            raise CloudError("CNB 的回应看不懂") from exc

    def check_private(self) -> None:
        """不带令牌也能拿到代码的就是公开仓库。CNB 对私有的、不存在的都回 401（2026-12-26 试过）。"""
        code = self._send("GET", f"{WEB}/{self.repo}.git/info/refs?service=git-upload-pack").status_code
        if code == 200:
            raise CloudError("这个仓库是公开的，谁都看得到，没有传。截图里有别人的名字，换成私有仓库再传")
        if code not in (401, 403, 404):
            raise CloudError(f"没能确认仓库是不是私有的（HTTP {code}），没有传，过一会儿再试")

    # ------------------------------------------------------------------ 传
    def upload(self, tag: str, title: str, body: str, package: Path) -> None:
        """传一个问题。传过的换成新的。"""
        self.check_private()
        about = {"name": title, "body": body, "draft": False, "prerelease": True, "make_latest": "false"}
        release = self._json("GET", f"releases/tags/{quote(tag)}")
        if release:
            self._json("PATCH", f"releases/{release['id']}", about)
        else:
            release = self._json("POST", "releases", {"tag_name": tag, "target_commitish": "main", **about})
        try:
            size = package.stat().st_size
            ticket = self._json("POST", f"releases/{release['id']}/asset-upload-url",
                                {"asset_name": package.name, "size": size, "overwrite": True, "ttl": 0})  # ttl 0：一直保留
            with open(package, "rb") as f:  # 这个地址是对象存储的，自带签名，不能带令牌
                resp = self._send("PUT", ticket["upload_url"], data=f, timeout=UPLOAD_TIMEOUT,
                                  headers={"Content-Type": "application/octet-stream", "Content-Length": str(size)})
            if resp.status_code >= 400:
                raise CloudError(f"附件没传上去（HTTP {resp.status_code}），过一会儿再试")
            confirm = urljoin(API, ticket["verify_url"])
        except (KeyError, TypeError) as exc:
            raise CloudError("CNB 的回应看不懂") from exc
        self._call("POST", confirm if "ttl=" in confirm else confirm + ("&" if "?" in confirm else "?") + "ttl=0")

    # ------------------------------------------------------------------ 取
    def listing(self) -> list[dict]:
        """传上去的全部问题，新的在前。"""
        out, page = [], 1
        while True:
            rows = self._json("GET", f"releases?page={page}&page_size={PAGE}") or []
            out += rows
            if len(rows) < PAGE:
                return out
            page += 1

    def download(self, tag: str, name: str) -> bytes:
        """会转到对象存储的临时地址，换了域名以后 requests 不会再带令牌。"""
        resp = self._call("GET", f"releases/download/{quote(tag)}/{quote(name)}", timeout=UPLOAD_TIMEOUT)
        if resp is None:
            raise CloudError(f"{tag} 里没有 {name}，可能没传完")
        return resp.content
