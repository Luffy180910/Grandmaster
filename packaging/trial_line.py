"""试用版放在哪里、怎么接起来。只有打开了开关的人（作者自己）收得到，好用再发正式版。

release.yml 里用，环境变量 GH_TOKEN 要能改 Release：
  python packaging/trial_line.py previous <releases 目录>             打包前：拿来上一个试用版，和它比着生成增量包
  python packaging/trial_line.py publish <releases 目录> <版本号> <说明>  打好以后：传上去
  python packaging/trial_line.py follow <releases 目录> <版本号>        发了正式版以后：把它接在试用版后面。
                                                                演练时加上 --dry-run，做出增量包、试装一遍，但不上传

所有试用版放在同一个标成「预发布」的 Release 里（标签 trial-build）。普通使用者的软件只看最新的正式版，看不到它。
里面的清单是一条线：正式版 → 试用版 → 试用版 → … → 下一个正式版，每个增量包都是和前一个比着做的，所以试用的人
一路都是增量更新。完整包只留最新的一个。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import zipfile
from pathlib import Path
from urllib.parse import quote

import check_delta
from mirror_cnb import FEED, GITHUB_API, VERSIONS, fetch, log, request  # 它会把 src 加进搜索路径，要放在 grandmaster 前面

from grandmaster.system.update_sources import GITHUB_REPO, TRIAL_TAG
from grandmaster.version import is_trial, version_key

GITHUB_UPLOADS = "https://uploads.github.com"


class TrialRelease:
    """GitHub 上放试用版的那个 Release。"""

    def __init__(self, token: str) -> None:
        self.headers = {"Accept": "application/vnd.github+json", "Authorization": f"Bearer {token}"}

    def call(self, method: str, path: str, body: dict | None = None):
        data = json.dumps(body).encode() if body is not None else None
        with request(method, f"{GITHUB_API}/repos/{GITHUB_REPO}/{path}", self.headers, data) as resp:
            raw = resp.read()
        return json.loads(raw) if raw.strip() else {}

    def find(self) -> dict | None:
        try:
            return self.call("GET", f"releases/tags/{TRIAL_TAG}")
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            raise

    def line(self) -> tuple[list[dict], dict[str, dict]]:
        """（清单里的每一项，新的在前；附件：文件名 → GitHub 上的信息）。还没有试用版时都是空的。"""
        assets = {a["name"]: a for a in (self.find() or {}).get("assets") or []}
        if FEED not in assets:
            return [], assets
        with request("GET", assets[FEED]["browser_download_url"]) as resp:
            return json.loads(resp.read().decode("utf-8-sig"))["Assets"], assets

    def upload(self, release: dict, name: str, path: Path) -> None:
        url = f"{GITHUB_UPLOADS}/repos/{GITHUB_REPO}/releases/{release['id']}/assets?name={quote(name)}"
        headers = {**self.headers, "Content-Type": "application/octet-stream", "Content-Length": str(path.stat().st_size)}
        for last in (False, False, True):  # 传到一半断了会留下一个坏的同名文件，先删掉再传
            for asset in self.call("GET", f"releases/{release['id']}")["assets"]:
                if asset["name"] == name:
                    self.call("DELETE", f"releases/assets/{asset['id']}")
            try:
                with open(path, "rb") as f:
                    request("POST", url, headers, f, timeout=300).close()
                return
            except OSError:  # HTTPError 也是 OSError
                if last:
                    raise

    def publish(self, entries: list[dict], files: list[Path], title: str, notes: str) -> None:
        """先传包，再换清单，最后删掉清单里没有的旧包：中间随时断掉，正在更新的人也不会出错。"""
        about = {"name": title, "body": notes, "draft": False, "prerelease": True, "make_latest": "false"}
        release = self.find() or self.call("POST", "releases", {
            "tag_name": TRIAL_TAG, "target_commitish": os.environ.get("GITHUB_SHA") or "main", **about})
        for path in files:
            self.upload(release, path.name, path)
        with tempfile.TemporaryDirectory() as tmp:
            feed = Path(tmp, FEED)
            feed.write_text(json.dumps({"Assets": entries}, ensure_ascii=False, indent=1), encoding="utf-8")
            self.upload(release, FEED, feed)
        self.call("PATCH", f"releases/{release['id']}", about)
        keep = {FEED, *(e["FileName"] for e in entries)}
        for asset in self.call("GET", f"releases/{release['id']}")["assets"]:
            if asset["name"] not in keep:
                self.call("DELETE", f"releases/assets/{asset['id']}")


def tip(entries: list[dict]) -> dict | None:
    """这条线上最新的那一个，只有它有完整包。"""
    return max((e for e in entries if e["Type"] == "Full"), key=lambda e: version_key(e["Version"]), default=None)


def older_deltas(entries: list[dict]) -> list[dict]:
    """接在后面的旧增量包，和正式版一样最多留最近几个版本；更新说明只留最新的。"""
    deltas = sorted((e for e in entries if e["Type"] == "Delta"), key=lambda e: version_key(e["Version"]), reverse=True)
    return [{**e, "NotesMarkdown": "", "NotesHTML": ""} for e in deltas[:VERSIONS - 1]]


def packed(releases: Path, version: str) -> list[dict]:
    """vpk 刚打好的这个版本在清单里的几项，完整包在前。"""
    entries = json.loads((releases / FEED).read_text(encoding="utf-8-sig"))["Assets"]
    return sorted((e for e in entries if e["Version"] == version), key=lambda e: e["Type"] != "Full")


def full_versions(releases: Path) -> list[str]:
    """目录里有哪些完整包，新的在前。"""
    return sorted((check_delta.version(p) for p in releases.glob("*-full.nupkg")), key=version_key, reverse=True)


def previous(github: TrialRelease, releases: Path) -> str:
    entries, assets = github.line()
    latest = tip(entries)
    have = full_versions(releases)
    if latest is None or (not is_trial(latest["Version"]) and have and version_key(have[0]) >= version_key(latest["Version"])):
        return "和最新的正式版比着做增量包" if have else "没有上一个版本，这次没有增量包"
    # 试用的人现在装着的就是它，哪怕这期间又发过正式版。别的完整包拿走，vpk 会和目录里最新的那个比
    for other in releases.glob("*-full.nupkg"):
        other.unlink()
    releases.mkdir(exist_ok=True)
    fetch(assets[latest["FileName"]], releases / latest["FileName"])
    return f"和试用的人装着的 {latest['Version']} 比着做增量包"


def publish(github: TrialRelease, releases: Path, version: str, notes: str) -> str:
    new = packed(releases, version)
    if not any(e["Type"] == "Full" for e in new):
        raise RuntimeError(f"没有打出 {version} 的完整包")
    entries, _ = github.line()
    base = next((v for v in full_versions(releases) if version_key(v) < version_key(version)), None)
    latest = tip(entries)
    if latest is not None and version_key(latest["Version"]) >= version_key(version):
        raise RuntimeError(f"已经有更新的试用版 {latest['Version']}")
    joined = latest is not None and latest["Version"] == base and any(e["Type"] == "Delta" for e in new)
    github.publish(new + (older_deltas(entries) if joined else []), [releases / e["FileName"] for e in new],
                   f"试用版 v{version}（作者试用，还没有正式发布）", notes)
    return f"试用版 {version} 已经发布，打开了试用开关的人点「检查更新」就能装上"


def follow(github: TrialRelease, releases: Path, version: str, dry_run: bool = False) -> str:
    entries, assets = github.line()
    latest = tip(entries)
    if latest is None or not is_trial(latest["Version"]):
        return "没有正在用的试用版，不用接"
    if version_key(latest["Version"]) > version_key(version):
        return f"试用版 {latest['Version']} 比这次的正式版新，先不接"
    full = next(e for e in packed(releases, version) if e["Type"] == "Full")
    with tempfile.TemporaryDirectory() as tmp:
        base, delta = Path(tmp, latest["FileName"]), Path(tmp, full["FileName"].replace("-full.", "-delta."))
        fetch(assets[latest["FileName"]], base)
        subprocess.run(["vpk", "delta", "generate", "--base", str(base), "--new", str(releases / full["FileName"]),
                        "--output", str(delta)], check=True, timeout=600)
        said = check_delta.compare(base, delta, releases / full["FileName"])
        if dry_run:
            return f"试过了，可以接在试用版 {latest['Version']} 后面。{said}"
        github.publish([full, delta_entry(full, delta), *older_deltas(entries)], [releases / full["FileName"], delta],
                       f"试用版（现在和正式版 v{version} 一样）", f"试用过的改动已经在正式版 v{version} 里了。")
    return f"正式版 {version} 接在试用版 {latest['Version']} 后面。{said}"


def delta_entry(full: dict, path: Path) -> dict:
    content = path.read_bytes()
    return {**full, "Type": "Delta", "FileName": path.name, "Size": len(content), "NotesMarkdown": "", "NotesHTML": "",
            "SHA1": hashlib.sha1(content).hexdigest().upper(), "SHA256": hashlib.sha256(content).hexdigest().upper()}


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # GitHub 的 Windows 机器默认 cp1252，打印中文会报错
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["previous", "publish", "follow"])
    ap.add_argument("releases", type=Path)
    ap.add_argument("version", nargs="?", default="")
    ap.add_argument("notes", nargs="?", type=Path)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    github = TrialRelease(os.environ.get("GH_TOKEN", ""))
    try:
        if args.what == "previous":
            log(previous(github, args.releases))
        elif args.what == "publish":
            log(publish(github, args.releases, args.version, args.notes.read_text(encoding="utf-8") if args.notes else ""))
        else:
            log(follow(github, args.releases, args.version, args.dry_run))
    except (RuntimeError, OSError, KeyError, ValueError, zipfile.BadZipFile, subprocess.SubprocessError) as exc:
        log(f"::error::试用版没弄好：{exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
