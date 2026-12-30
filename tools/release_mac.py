"""在 Mac 上发正式版：打包、自检、试装增量包，再上传到 GitHub Releases、给源码打标签、让试用的人接上、同步到 CNB。

用法：python tools/release_mac.py              正式发布，上传前会再问一次
      python tools/release_mac.py --dry-run    照样下最新数据、算版本号、打包、试装增量包，但什么都不传
      python tools/release_mac.py --github 组织/仓库 --cnb 组织/仓库    传到别的仓库，默认是软件更新用的（update_sources.py）

打包那几步和 pack_mac.py 是同一套（build），只是版本号照云端算（release_plan.py，等于手动运行 release.yml），数据一定下最新的。
上传用的也是云端那条 vpk upload，发布页的说明照云端改。和云端不一样的只有一处：增量包不能用时不退回只发完整包，
停下来先查原因（AGENTS.md 第 6 节第 1 条），真要发加 --allow-no-delta。

令牌：GitHub 的读 GH_TOKEN，没有就用 gh auth token，再没有当场输入，要能写那个仓库的 Release；CNB 的读 CNB_TOKEN，
没有就从钥匙串里取（KEYCHAIN），再没有当场输入，直接回车这次不同步国内。都不写进文件。
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
from pathlib import Path

from mac_toolbox import ROOT, PackError, Toolbox
from pack_mac import DIST, LOG, PACK, RELEASES, build, inputs, next_version, run

sys.path.insert(0, str(ROOT / "packaging"))

import mirror_cnb  # noqa: E402
import release_plan  # noqa: E402
from grandmaster.system.update_sources import CHANNEL, CNB_REPO, GITHUB_REPO, package_version  # noqa: E402

# 作者 2026-12-26 把 CNB 令牌存进了这台 Mac 的钥匙串
KEYCHAIN = ("security", "find-generic-password", "-s", "grandmaster-cnb", "-a", "cnb", "-w")


def git(*args: str, ok: tuple[int, ...] = (0,)) -> str:
    done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
    if done.returncode not in ok:
        raise PackError(f"git {' '.join(args)} 没成功：{done.stderr.strip()[-300:]}")
    return done.stdout.strip()


def github(method: str, path: str, token: str, body: dict | None = None):
    """GitHub 的接口。找不到时返回 None。"""
    headers = {"Accept": "application/vnd.github+json", **({"Authorization": f"Bearer {token}"} if token else {})}
    data = None
    if body is not None:
        data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
    try:
        with mirror_cnb.request(method, f"{mirror_cnb.GITHUB_API}/{path}", headers, data) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        if exc.code in (401, 403):
            raise PackError(f"GitHub 不让做（HTTP {exc.code}）：令牌过期了，或者没有这个仓库的权限") from exc
        raise PackError(f"GitHub 返回 HTTP {exc.code}") from exc
    return json.loads(raw) if raw.strip() else {}


def repo_of(url: str) -> str:
    found = re.search(r"github\.com[:/]+(.+?)(?:\.git)?/?$", url)
    return found[1] if found else ""


def check_code(dry_run: bool, any_branch: bool) -> tuple[str, str]:
    """（这次的提交，源码仓库）。发出去的要和 GitHub 上的一模一样，以后才查得清。"""
    git("fetch", "--tags", "--force", "--quiet", "origin")  # 版本号接着已经发布的标签算
    head, branch = git("rev-parse", "HEAD"), git("rev-parse", "--abbrev-ref", "HEAD")
    print(f"分支 {branch}，提交 {head[:8]}", flush=True)
    problems = []
    if branch != "main" and not any_branch:
        problems.append(f"正式版要从 main 发，现在在 {branch}（真要从这个分支发，加 --any-branch）")
    if git("status", "--porcelain"):
        problems.append("有没提交的改动，先提交并推送")
    elif git("rev-parse", "--verify", "--quiet", f"origin/{branch}", ok=(0, 1)) != head:
        problems.append(f"本机的 {branch} 和 GitHub 上的不一样，先 git pull 或 git push")
    if problems and not dry_run:
        raise PackError("；".join(problems))
    for problem in problems:
        print(f"注意：{problem}。试打没关系", flush=True)
    return head, repo_of(git("remote", "get-url", "origin"))


def ask_secret(name: str, prompt: str, command: tuple[str, ...] = ()) -> str:
    if os.environ.get(name):
        return os.environ[name].strip()
    if command:
        try:
            done = subprocess.run(command, capture_output=True, encoding="utf-8")
            if done.returncode == 0 and done.stdout.strip():
                return done.stdout.strip()
        except OSError:
            pass
    return getpass.getpass(prompt).strip() if sys.stdin.isatty() else ""


def check_target(repo: str, token: str, tag: str) -> None:
    found = github("GET", f"repos/{repo}", token)
    if not found:
        raise PackError(f"看不到 GitHub 仓库 {repo}：没有这个仓库，或者令牌没有它的权限")
    if found.get("private"):
        raise PackError(f"{repo} 是私有仓库：使用者的软件不登录下载不到更新，同步到 CNB 时也下载不到文件。"
                        "安装包要发到一个公开的仓库，用 --github 指定")
    if github("GET", f"repos/{repo}/releases/tags/{tag}", token):
        raise PackError(f"{repo} 上已经有 {tag} 了")


def mirror(repo: str, cnb: str, token: str) -> int:
    """把 GitHub 上最新的版本同步到 CNB。仓库可以和软件里写的不一样：mirror_cnb 本来就是临时换上地址同步旧仓库的。"""
    releases = f"https://cnb.cool/{cnb}/-/releases"
    mirror_cnb.README = (mirror_cnb.README.replace(mirror_cnb.CNB_RELEASES, releases)
                         .replace(f"github.com/{mirror_cnb.GITHUB_REPO}", f"github.com/{repo}"))
    mirror_cnb.GITHUB_REPO = repo
    return mirror_cnb.sync_to((cnb, releases, f"https://cnb.cool/{cnb}.git"), token, False)


def release(args: argparse.Namespace, box: Toolbox) -> str:
    head, source = check_code(args.dry_run, args.any_branch)
    token = ask_secret("GH_TOKEN", f"GitHub 令牌（要能写 {args.github} 的 Release）：", ("gh", "auth", "token")) if not args.dry_run \
        else os.environ.get("GH_TOKEN", "")
    if not args.dry_run and not token:
        raise PackError("没有 GitHub 令牌，传不了 Release")
    os.environ["GH_TOKEN"] = token  # mirror_cnb、trial_line 从这里读，只在这次运行里
    if args.github != GITHUB_REPO:
        print(f"注意：软件现在从 {GITHUB_REPO} 更新，这次传到 {args.github}。装好的软件收不到，除非 update_sources.py 也改过去并发了一版")
    if not args.dry_run:
        source = (github("GET", f"repos/{source}", token) or {}).get("full_name", source)  # origin 可能还是改名前的地址

    package, env, data = inputs(box, fresh_data=True, aramkit_dir=args.aramkit)
    latest = json.loads((data / "latest.json").read_text(encoding="utf-8-sig"))
    seq, patch = int(latest["seq"]), latest["patch"]
    plan = release_plan.make_plan("release", seq, forced=True)  # 本机发布就是作者说了要发，攒着的一起发
    version, tag = f"{plan.number}.{seq}", f"v{plan.number}.{seq}"
    if git("tag", "--list", tag):
        if not args.dry_run:
            raise PackError(f"{tag} 已经发布过了：没有新的说明文件，也没有新一期数据")
        version = next_version(package_version(package.name))
        print(f"注意：{tag} 已经发布过，这次试打用 {version}", flush=True)
    if not args.dry_run:
        check_target(args.github, token, tag)
    cnb_token = "" if args.dry_run or args.skip_cnb else ask_secret(
        "CNB_TOKEN", f"CNB 令牌（要有 {args.cnb} 的代码和 Release 读写权限；直接回车这次不同步国内）：", KEYCHAIN)
    print(f"版本号 {version}（{patch} 数据第 {seq} 期）", flush=True)

    try:
        build(env, package, version, seq, int(time.time()), notes=plan.notes)
    except PackError as exc:
        if not args.allow_no_delta or not any(step in str(exc) for step in ("做安装包", "试装增量包")):
            raise
        print("注意：增量包不能用，按 --allow-no-delta 改为只发完整包，使用者这次要多下载几十 MB", flush=True)
        for old in RELEASES.glob(f"*{version}*"):
            old.unlink()
        run("做安装包（只有完整包）", "vpk", *PACK, "-v", version, "--releaseNotes", "dist/release_notes.md", "-o", "dist/releases",
            "--delta", "none", env=env)
    for path in sorted(RELEASES.iterdir()):
        print(f"  {path.name:60} {path.stat().st_size / 1e6:8.1f} MB")
    if args.dry_run:
        return f"试打好了 {version}，什么都没有传。在 {RELEASES}"

    where = "不同步国内" if not cnb_token else f"再同步到 https://cnb.cool/{args.cnb}"
    print(f"\n要把 {tag} 发布到 https://github.com/{args.github}/releases，{where}。发出去以后使用者的软件会自动下载，没法收回。")
    if not args.yes and input("确定发布吗？输入 y 发布，其他任意键取消：").strip().lower() != "y":
        return f"取消了，什么都没有传。打好的包在 {RELEASES}"

    upload = ["vpk", "upload", "github", "--repoUrl", f"https://github.com/{args.github}", "--token", token, "--channel", CHANNEL,
              "-o", "dist/releases", "--publish", "--releaseName", f"Grandmaster {tag}（{patch} 数据第 {seq} 期）", "--tag", tag,
              "--skip-updates"]
    if args.github.lower() == source.lower():  # 发到单独的发行版仓库时那边没有这个提交，用它默认分支的
        upload += ["--targetCommitish", head]
    run("上传到 GitHub", *upload, env=env)
    published = github("GET", f"repos/{args.github}/releases/tags/{tag}", token)
    notes = (DIST / "release_notes.md").read_text(encoding="utf-8")
    if not published or github("PATCH", f"repos/{args.github}/releases/{published['id']}", token, {"body": notes}) is None:
        print(f"注意：发布页的说明没写上，版本已经发出去了。说明在 {DIST / 'release_notes.md'}")

    # 下一次的版本号看源码仓库里的标签算，标签要回到源码仓库
    git("fetch", "--tags", "--force", "--quiet", "origin")
    if not git("tag", "--list", tag):
        git("tag", tag, head)
        if subprocess.run(["git", "push", "-q", "origin", f"refs/tags/{tag}"], cwd=ROOT).returncode:
            print(f"注意：标签没推上去，下次算版本号会出错。手动运行：git push origin refs/tags/{tag}")

    if plan.follow:
        if args.github != GITHUB_REPO:
            print("注意：试用版在软件里写的仓库，这次发到了别处，不接试用版")
        elif subprocess.run([sys.executable, "packaging/trial_line.py", "follow", "dist/releases", version],
                            cwd=ROOT, env={**env, "GH_TOKEN": token}).returncode:
            print("注意：试用的人没接上，不影响正式版，下次发布会再试")

    if not cnb_token:
        print("注意：没有同步到国内。以后补：设好 CNB_TOKEN 运行 python tools/release_mac.py --mirror-only")
    elif mirror(args.github, args.cnb, cnb_token):
        print("注意：没有同步到国内。上次没传完的会接着传，再运行一次：python tools/release_mac.py --mirror-only")
    return f"发布好了 {tag}：https://github.com/{args.github}/releases/tag/{tag}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="在 Mac 上发 Grandmaster 正式版")
    ap.add_argument("--dry-run", action="store_true", help="只打包、试装增量包，什么都不传")
    ap.add_argument("--github", default=GITHUB_REPO, help=f"传到哪个 GitHub 仓库，默认 {GITHUB_REPO}")
    ap.add_argument("--cnb", default=CNB_REPO, help=f"同步到哪个 CNB 仓库，默认 {CNB_REPO}")
    ap.add_argument("--skip-cnb", action="store_true", help="这次不同步到国内")
    ap.add_argument("--mirror-only", action="store_true", help="不打包，只把 GitHub 上最新的版本同步到 CNB")
    ap.add_argument("--any-branch", action="store_true", help="允许从 main 以外的分支发布")
    ap.add_argument("--allow-no-delta", action="store_true", help="增量包不能用时只发完整包")
    ap.add_argument("--aramkit", type=Path, help="本地 ARAMKit 数据目录（含 stats.zip、resources-zh-CN.zip）")
    ap.add_argument("-y", "--yes", action="store_true", help="上传前不再问")
    args = ap.parse_args(argv)
    if args.mirror_only:
        token = ask_secret("CNB_TOKEN", f"CNB 令牌（要有 {args.cnb} 的代码和 Release 读写权限）：", KEYCHAIN)
        return mirror(args.github, args.cnb, token) if token else 1
    if sys.platform != "darwin":
        print("这个只能在 Mac 上用。云端发布看 docs/dev/release.md")
        return 1
    if sys.version_info < (3, 11):
        print(f"要用 Python 3.11 以上，这个是 {sys.version.split()[0]}。先进入项目的虚拟环境")
        return 1
    started = time.monotonic()
    DIST.mkdir(exist_ok=True)
    LOG.unlink(missing_ok=True)
    box = Toolbox()
    try:
        with box.busy():
            box.prepare()
            said = release(args, box)
    except PackError as exc:
        print(exc)
        return 1
    print(f"\n{said}（一共 {time.monotonic() - started:.0f} 秒）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
