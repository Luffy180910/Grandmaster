"""把 GitHub 上最新的版本同步到 CNB（腾讯的代码托管，cnb.cool），国内不用连 GitHub 也能更新和下载安装包。

用法：python packaging/mirror_cnb.py            环境变量 CNB_TOKEN 是 CNB 的访问令牌，要有代码和 Release 的读写权限
      python packaging/mirror_cnb.py --dry-run  只看看要同步什么

每次发布后运行，每天也跑一次：已经同步过就什么都不做，上次没传完的接着传。

清单（releases.windows.json）不是照搬，而是把最近十个版本的合在一起，这些版本的增量包也都带上：软件只看得到 CNB 上最新的
那一个版本，只放一个增量包的话，隔了几个版本没更新的人就要下完整包。文件全部传好、核对过，才把它设为最新版本，
所以使用者看不到传到一半的样子。旧版本在 CNB 上用不着，只留几个，GitHub 上的不动。

写在 ``CNB_OLD_REPOS`` 里的旧仓库也同步一份：旧版软件只认那个地址。现在是空的，原因见那里。

试用版（``trial_line.py`` 发到 GitHub 上的那一个 Release）也同步一份，照搬就行。它不能变成「最新版本」，不然所有人都会
收到，所以换清单之前和之后都看一眼「最新版本」还是不是正式版。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from grandmaster.system.update_sources import CHANNEL, CNB_OLD_REPOS, CNB_RELEASES, CNB_REPO, GITHUB_REPO, TRIAL_TAG  # noqa: E402
from grandmaster.version import USER_AGENT, is_trial  # noqa: E402

GITHUB_API = "https://api.github.com"
CNB_API = "https://api.cnb.cool"
CNB_GIT = f"https://cnb.cool/{CNB_REPO}.git"
# 也要同步的旧仓库：（仓库, 下载页, git 地址）
OLD_TARGETS = tuple((repo, f"https://cnb.cool/{repo}/-/releases", f"https://cnb.cool/{repo}.git") for repo in CNB_OLD_REPOS)
FEED = f"releases.{CHANNEL}.json"
OLD_FEED = "releases.win.json"  # 改名以前（0.29 及以前）的频道，软件已经认不出来了。0.30 发布以后用不到
VERSIONS = 10  # 清单里放最近几个版本的增量包，和软件从 GitHub 查时能看到的一样多
KEEP = 5  # CNB 上留最近几个版本。一个版本约 200 MB，免费空间是 100 GB
WAITS = (3, 10, 30)  # 网络出错后等几秒再试
SETTLE = (3, 10, 30, 60, 120)  # 设为最新版本以后，隔几秒看一次生效了没有
# 核对时和软件（Velopack）发一样的请求，免得这里能下、软件却下不了
SOFTWARE = {"User-Agent": "ureq/3"}
QUERY = "?localVersion=0.1.0&id=Grandmaster&stagingId=mirror"
README = f"""# Grandmaster：国内下载

[下载安装版]({CNB_RELEASES}/latest/download/Grandmaster-windows-Setup.exe)，
或者 [免安装版]({CNB_RELEASES}/latest/download/Grandmaster-windows-Portable.zip)（解压后运行 `Grandmaster.exe`）。装好以后会自动更新。

这里只放安装包，和 GitHub 上发布的一模一样。源码和使用说明见 https://github.com/{GITHUB_REPO} 。

大乱斗数据来自 https://github.com/czgreat/aramhex-data （CC BY-NC 4.0，不可商用），其他数据来源见 GitHub 上的说明。
"""


class MirrorError(RuntimeError):
    pass


def log(text: str) -> None:
    print(text, flush=True)


def version(tag: str) -> tuple[int, ...]:
    """v0.17.29 → (0, 17, 29)；不是版本号的返回空。"""
    return tuple(int(x) for x in tag[1:].split(".")) if re.fullmatch(r"v\d+\.\d+\.\d+", tag) else ()


def request(method: str, url: str, headers: dict | None = None, data=None, timeout: float = 60):
    """发一个请求。连不上、超时和服务器出错会重试；其他错误（没权限、找不到）马上抛 ``HTTPError``。"""
    for wait in (*WAITS, None):
        if hasattr(data, "seek"):
            data.seek(0)
        req = urllib.request.Request(url, data, {"User-Agent": USER_AGENT, **(headers or {})}, method=method)
        try:
            return urllib.request.urlopen(req, timeout=timeout)
        except urllib.error.HTTPError as exc:
            if wait is None or (exc.code < 500 and exc.code not in (408, 429)):
                raise
            reason = f"HTTP {exc.code}"
        except OSError as exc:  # 连不上、超时
            if wait is None:
                raise
            reason = str(exc)
        log(f"{urlsplit(url).netloc} 没有响应（{reason}），{wait} 秒后再试")
        time.sleep(wait)


# ---------------------------------------------------------------------- GitHub
def github(path: str):
    token = os.environ.get("GH_TOKEN", "")
    headers = {"Accept": "application/vnd.github+json", **({"Authorization": f"Bearer {token}"} if token else {})}
    with request("GET", f"{GITHUB_API}/repos/{GITHUB_REPO}/{path}", headers) as resp:
        return json.load(resp)


def recent_releases() -> list[dict]:
    """最近的正式版本，新的在前。"""
    found = [r for r in github(f"releases?per_page={VERSIONS + 5}")  # 多要几个：里面可能有试用版
             if version(r["tag_name"]) and not r["draft"] and not r["prerelease"]]
    return sorted(found, key=lambda r: version(r["tag_name"]), reverse=True)[:VERSIONS]


def trial_release() -> dict | None:
    """试用版的 Release；还没有时返回 None。"""
    try:
        return github(f"releases/tags/{TRIAL_TAG}")
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise


def plan(releases: list[dict]) -> tuple[bytes, dict[str, dict]]:
    """要放到 CNB 上的东西：合并好的清单，和其他文件（文件名 → GitHub 上的附件）。"""
    latest = {a["name"]: a for a in releases[0]["assets"]}
    entries, files = [], {name: a for name, a in latest.items() if name.endswith((".exe", ".zip"))}
    for release in releases:
        assets = {a["name"]: a for a in release["assets"]}
        if FEED not in assets:
            break
        with request("GET", assets[FEED]["browser_download_url"]) as resp:
            listed = [e for e in json.loads(resp.read().decode("utf-8-sig"))["Assets"] if e["FileName"] in assets]
        deltas = [e for e in listed if e["Type"] == "Delta"]
        if release is releases[0]:
            entries += listed
        else:  # 以前的版本只要增量包，更新说明也用不着
            entries += [{**e, "NotesMarkdown": "", "NotesHTML": ""} for e in deltas]
        if not deltas:  # 这一版没有增量包，再早的接不上了
            break
    if not any(e["Type"] == "Full" for e in entries):
        raise MirrorError(f"GitHub 上的 {releases[0]['tag_name']} 里没有完整包")
    everything = {a["name"]: a for r in releases for a in r["assets"]}
    files.update({e["FileName"]: everything[e["FileName"]] for e in entries})
    return json.dumps({"Assets": entries}, ensure_ascii=False, indent=1).encode("utf-8"), files


def fetch(asset: dict, target: Path) -> None:
    digest = hashlib.sha256()
    with request("GET", asset["browser_download_url"], timeout=120) as resp, open(target, "wb") as f:
        while chunk := resp.read(1 << 20):
            f.write(chunk)
            digest.update(chunk)
    want = (asset.get("digest") or "").removeprefix("sha256:")
    if target.stat().st_size != asset["size"] or (want and want != digest.hexdigest()):
        raise MirrorError(f"从 GitHub 下载的 {asset['name']} 不完整")


# ---------------------------------------------------------------------- CNB
class Cnb:
    """CNB 的 Release 接口：https://api.cnb.cool"""

    def __init__(self, token: str) -> None:
        self.token = token

    def call(self, method: str, path: str, body: dict | None = None):
        """path 是仓库后面的部分，也可以是 CNB 给的完整地址。GET 找不到时返回 None。"""
        url = path if "://" in path else f"{CNB_API}/{CNB_REPO}/-/{path}"
        if urlsplit(url).netloc != urlsplit(CNB_API).netloc:
            raise MirrorError(f"令牌只能发给 CNB，不能发给 {urlsplit(url).netloc}")
        headers = {"Authorization": f"Bearer {self.token}", "Accept": "application/json",
                   "Content-Type": "application/json"}
        try:
            with request(method, url, headers, json.dumps(body).encode() if body is not None else None) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 404 and method == "GET":
                return None
            if exc.code in (401, 403):
                raise MirrorError("CNB 不认这个令牌：过期了，或者没有代码和 Release 的读写权限") from exc
            raise MirrorError(f"CNB 返回 HTTP {exc.code}：{exc.read().decode('utf-8', errors='replace')[:300]}") from exc
        return json.loads(raw) if raw.strip() else {}

    def release(self, tag: str, title: str, prerelease: bool = False) -> str:
        """这个版本的 Release 编号；没有就新建一个，先不设为最新版本。"""
        found = self.call("GET", f"releases/tags/{tag}") or self.call("POST", "releases", {
            "tag_name": tag, "target_commitish": "main", "name": title,
            "draft": False, "prerelease": prerelease, "make_latest": "false"})
        return found["id"]

    def sizes(self, release_id: str) -> dict[str, int]:
        """已经传好的文件和它们的大小。"""
        return {a["name"]: int(a["size"]) for a in (self.call("GET", f"releases/{release_id}") or {}).get("assets") or []}

    def upload(self, release_id: str, name: str, path: Path) -> None:
        size = path.stat().st_size
        ticket = self.call("POST", f"releases/{release_id}/asset-upload-url",
                           {"asset_name": name, "size": size, "overwrite": True, "ttl": 0})  # ttl 是保留几天，0 为一直保留
        with open(path, "rb") as f:  # 这个地址是对象存储的，自带签名，不能带令牌
            headers = {"Content-Type": "application/octet-stream", "Content-Length": str(size)}
            request("PUT", ticket["upload_url"], headers, f, timeout=120).close()
        confirm = urljoin(CNB_API, ticket["verify_url"])
        self.call("POST", confirm if "ttl=" in confirm else confirm + ("&" if "?" in confirm else "?") + "ttl=0")

    def copy(self, release_id: str, files: dict[str, dict]) -> None:
        """把 GitHub 上的这些文件传过来，上次传好的不重传。"""
        have = self.sizes(release_id)
        with tempfile.TemporaryDirectory() as tmp:
            def one(name: str) -> None:
                size = files[name]["size"]
                if have.get(name) == size:
                    log(f"{name} 上次已经传好")
                    return
                path, started = Path(tmp, name), time.monotonic()
                fetch(files[name], path)
                self.upload(release_id, name, path)
                path.unlink()
                log(f"{name} 传好了（{size / 1e6:.1f} MB，{time.monotonic() - started:.0f} 秒）")

            with ThreadPoolExecutor(4) as pool:
                list(pool.map(one, files))  # 有一个没传成就在这里报错，其他的照样传完，下次不用重传

    def finish(self, release_id: str, feed: bytes, files: dict[str, dict], title: str, notes: str, latest: bool) -> None:
        """包都传好了：换上清单，核对大小，再改标题和说明。latest 是设为最新版本，不是的标成预发布。"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, FEED)
            path.write_bytes(feed)
            self.upload(release_id, FEED, path)
        want, have = {FEED: len(feed), **{name: a["size"] for name, a in files.items()}}, self.sizes(release_id)
        if wrong := [name for name in want if have.get(name) != want[name]]:
            raise MirrorError("CNB 上的文件不完整：" + "、".join(wrong))
        self.call("PATCH", f"releases/{release_id}", {
            "name": title, "body": notes, "draft": False, "prerelease": not latest, "make_latest": "true" if latest else "false"})

    def keep_only(self, release_id: str, names: set[str]) -> None:
        for asset in (self.call("GET", f"releases/{release_id}") or {}).get("assets") or []:
            if asset["name"] not in names:
                self.call("DELETE", f"releases/{release_id}/assets/{asset['id']}")

    def prune(self, latest: str) -> None:
        """删掉 CNB 上比较早的版本，腾出空间。"""
        found = [r for r in self.call("GET", "releases?page=1&page_size=100") or []
                 if version(r["tag_name"]) and r["tag_name"] != latest]
        for old in sorted(found, key=lambda r: version(r["tag_name"]), reverse=True)[KEEP - 1:]:
            for asset in (self.call("GET", f"releases/{old['id']}") or {}).get("assets") or []:
                self.call("DELETE", f"releases/{old['id']}/assets/{asset['id']}")
            self.call("DELETE", f"releases/{old['id']}")
            log(f"删掉 CNB 上的旧版本 {old['tag_name']}")


def write_readme(token: str, update: bool = False) -> None:
    """仓库首页的下载说明。刚建好的空仓库没有 main 分支，建不了 Release，所以先放进去；update 是已经有了也换成现在的。"""
    def git(*args: str, cwd: str | None = None) -> str:
        login = '!f() { echo username=cnb; echo "password=$CNB_TOKEN"; }; f'  # 不把令牌写在地址里，免得出现在日志上
        done = subprocess.run(["git", "-c", "credential.helper=", "-c", f"credential.helper={login}", *args],
                              env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "CNB_TOKEN": token}, cwd=cwd, timeout=120,
                              capture_output=True, encoding="utf-8", errors="replace")
        if done.returncode:
            raise MirrorError(f"用不了 CNB 上的仓库 {CNB_REPO}：还没建，或者令牌没有代码的读写权限。{done.stderr.strip()[-300:]}")
        return done.stdout

    empty = not git("ls-remote", "--heads", CNB_GIT, "main").strip()
    if not empty and not update:
        return
    with tempfile.TemporaryDirectory() as tmp:
        if empty:
            git("init", "-q", "-b", "main", cwd=tmp)
        else:
            git("clone", "-q", "--depth", "1", "-b", "main", CNB_GIT, tmp)
        page = Path(tmp, "README.md")
        if page.exists() and page.read_text(encoding="utf-8") == README:
            return
        page.write_text(README, encoding="utf-8", newline="\n")
        git("add", "README.md", cwd=tmp)
        git("-c", "user.name=Grandmaster", "-c", "user.email=noreply@github.com",
            "commit", "-q", "-m", "下载说明", cwd=tmp)
        git("push", "-q", CNB_GIT, "main", cwd=tmp)
    log("CNB 仓库首页的下载说明已经写好")


# ---------------------------------------------------------------------- 核对
def public_feed(where: str = "latest/download") -> bytes | None:
    """使用者现在从 CNB 看到的清单；还没有时返回 None。"""
    try:
        with request("GET", f"{CNB_RELEASES}/{where}/{FEED}{QUERY}", SOFTWARE) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise


def check_public(feed: bytes, files: dict[str, dict], where: str = "latest/download") -> None:
    """不登录看一遍：清单是新的，每个文件都能下、能断点续传、大小对得上。"""
    for wait in (*SETTLE, None):
        if public_feed(where) == feed:
            break
        if wait is None:
            raise MirrorError("已经传好了，但是从 CNB 看到的清单还是旧的")
        time.sleep(wait)
    for name, asset in files.items():
        with request("GET", f"{CNB_RELEASES}/{where}/{name}", {**SOFTWARE, "Range": "bytes=0-0"}) as resp:
            total = (resp.headers.get("Content-Range") or "").rpartition("/")[2]
            if resp.status != 206 or total != str(asset["size"]):
                raise MirrorError(f"从 CNB 下载 {name} 不对：HTTP {resp.status}，"
                                  f"大小 {total or '未知'}，应该是 {asset['size']}")


def mirror(token: str, dry_run: bool = False) -> str:
    releases = recent_releases()
    if not releases:
        return "GitHub 上还没有发布过版本"
    tag, title = releases[0]["tag_name"], releases[0].get("name") or releases[0]["tag_name"]
    if OLD_FEED in {a["name"] for a in releases[0]["assets"]}:
        return f"最新的 {tag} 还是改名以前的，等下一个版本发布了再同步"
    feed, files = plan(releases)
    if public_feed() == feed:
        return f"CNB 上已经是 {tag}，不用同步"
    summary = f"{len(files)} 个文件，共 {sum(a['size'] for a in files.values()) / 1e6:.0f} MB"
    if dry_run:
        return f"要同步 {tag}：{summary}\n" + "\n".join(files)
    write_readme(token)
    cnb = Cnb(token)
    release_id = cnb.release(tag, title)
    cnb.copy(release_id, files)
    cnb.finish(release_id, feed, files, title, releases[0].get("body") or "", latest=True)
    check_public(feed, files)
    # 已经同步好了，后面这些没做成不算失败。首页要等新版本能下了再换：安装包改过名的话，早换了链接就是空的
    for what, job in (("首页的下载说明没更新", lambda: write_readme(token, update=True)), ("旧版本没删掉", lambda: cnb.prune(tag))):
        try:
            job()
        except (MirrorError, OSError, subprocess.TimeoutExpired) as exc:
            log(f"::warning::CNB 上{what}：{exc}")
    return f"{tag} 已经同步到 CNB：{summary}"


def mirror_trial(token: str, dry_run: bool = False) -> str:
    release = trial_release()
    assets = {a["name"]: a for a in (release or {}).get("assets") or []}
    if release is None or FEED not in assets:
        return "还没有试用版"
    with request("GET", assets[FEED]["browser_download_url"]) as resp:
        feed = resp.read()
    entries = json.loads(feed.decode("utf-8-sig"))["Assets"]
    where, newest = f"download/{TRIAL_TAG}", next(e["Version"] for e in entries if e["Type"] == "Full")
    if public_feed(where) == feed:
        return f"CNB 上的试用版已经是 {newest}，不用同步"
    files = {e["FileName"]: assets[e["FileName"]] for e in entries}
    if dry_run:
        return f"要同步试用版 {newest}：{len(files)} 个文件"
    cnb = Cnb(token)
    title = release.get("name") or TRIAL_TAG
    release_id = cnb.release(TRIAL_TAG, title, prerelease=True)
    cnb.copy(release_id, files)
    check_latest_is_stable(cnb)
    cnb.finish(release_id, feed, files, title, release.get("body") or "", latest=False)
    check_latest_is_stable(cnb)
    check_public(feed, files, where)
    cnb.keep_only(release_id, {FEED, *files})
    return f"试用版 {newest} 已经同步到 CNB"


def check_latest_is_stable(cnb: Cnb) -> None:
    """所有人的软件都看「最新版本」，它必须是正式版。万一 CNB 把试用版当成了最新的，马上改回来，并且报错。"""
    feed = public_feed()
    versions = [e["Version"] for e in json.loads(feed.decode("utf-8-sig"))["Assets"]] if feed else []
    if versions and not any(is_trial(v) for v in versions):
        return
    tag = recent_releases()[0]["tag_name"]
    cnb.call("PATCH", f"releases/{cnb.release(tag, tag)}", {"draft": False, "prerelease": False, "make_latest": "true"})
    raise MirrorError(f"CNB 上的最新版本不是正式版，已经改回 {tag}。先不要再发试用版，查清原因")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    token = os.environ.get("CNB_TOKEN", "").strip()
    if not token and not args.dry_run:
        log("::warning::没有设置 CNB_TOKEN，这次不同步到国内，使用者还是从 GitHub 更新")
        return 0
    failed = 0
    for target in ((CNB_REPO, CNB_RELEASES, CNB_GIT), *OLD_TARGETS):  # 一个仓库没成也试下一个
        failed |= sync_to(target, token, args.dry_run)
    return failed


def sync_to(target: tuple[str, str, str], token: str, dry_run: bool) -> int:
    """把正式版和试用版同步到一个 CNB 仓库。旧仓库用同一套代码：临时换上它的地址，做完换回来。"""
    global CNB_REPO, CNB_RELEASES, CNB_GIT
    saved, (CNB_REPO, CNB_RELEASES, CNB_GIT) = (CNB_REPO, CNB_RELEASES, CNB_GIT), target
    failed = 0
    try:
        for what, job in (("正式版", mirror), ("试用版", mirror_trial)):  # 一个没成也试另一个
            try:
                log(f"{CNB_REPO}：{job(token, dry_run)}")
            except (MirrorError, OSError, KeyError, ValueError, StopIteration, subprocess.TimeoutExpired) as exc:
                failed = 1
                log(f"::error::{what}没有同步到国内的 {CNB_REPO}：{exc}")
    finally:
        CNB_REPO, CNB_RELEASES, CNB_GIT = saved
    return failed


if __name__ == "__main__":
    raise SystemExit(main())
