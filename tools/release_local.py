"""本机发布（tools/release_local.ps1）用到的几步，都是调 packaging/ 里现成的代码，不另写一套。

  python tools/release_local.py info
      打印软件现在从哪里更新、程序 ID、频道、vpk 版本（JSON），发布脚本拿它们当默认值
  python tools/release_local.py plan <aramhex-data 目录> <说明写到哪个文件>
      照 release.yml 第一步算版本号（相当于手动运行 release.yml），更新说明写进文件，打印 JSON
  python tools/release_local.py mirror --github <组织/仓库> --cnb <组织/仓库> [--dry-run]
      把 GitHub 上最新的版本同步到 CNB，令牌从环境变量 CNB_TOKEN 读。仓库可以和软件里写的不一样
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packaging"))  # mirror_cnb、release_plan 会把 src 加进搜索路径
sys.path.insert(1, str(ROOT / "src"))


def info() -> dict:
    from grandmaster.system.update_sources import CHANNEL, CNB_REPO, GITHUB_REPO
    from grandmaster.system.updater import PACK_ID

    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    vpk = re.search(r'VPK_VERSION: "([\d.]+)"', workflow)
    return {"github": GITHUB_REPO, "cnb": CNB_REPO, "pack_id": PACK_ID, "channel": CHANNEL, "vpk": vpk[1] if vpk else ""}


def plan(data: Path, notes: Path) -> dict:
    import release_plan

    latest = json.loads((data / "latest.json").read_text(encoding="utf-8-sig"))
    seq, patch = int(latest["seq"]), str(latest["patch"])
    # 本机发布就是作者说了要发：和手动运行 release.yml 一样，攒着的改动也一起发
    result = release_plan.make_plan("release", seq, forced=True)
    notes.write_text(result.notes, encoding="utf-8")
    return {"version": f"{result.number}.{seq}", "seq": seq, "patch": patch, "follow": result.follow}


def mirror(github: str, cnb: str, dry_run: bool) -> int:
    import os

    import mirror_cnb

    token = os.environ.get("CNB_TOKEN", "").strip()
    if not token and not dry_run:
        mirror_cnb.log("没有 CNB_TOKEN，不同步到国内")
        return 1
    releases = f"https://cnb.cool/{cnb}/-/releases"
    # 首页的下载说明里写着这两个地址，换了仓库也跟着换
    mirror_cnb.README = (mirror_cnb.README.replace(mirror_cnb.CNB_RELEASES, releases)
                         .replace(f"github.com/{mirror_cnb.GITHUB_REPO}", f"github.com/{github}"))
    mirror_cnb.GITHUB_REPO = github
    return mirror_cnb.sync_to((cnb, releases, f"https://cnb.cool/{cnb}.git"), token, dry_run)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")  # Windows 的终端默认不是 UTF-8，打印中文会报错
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("info")
    p = sub.add_parser("plan")
    p.add_argument("data", type=Path)
    p.add_argument("notes", type=Path)
    m = sub.add_parser("mirror")
    m.add_argument("--github", required=True)
    m.add_argument("--cnb", required=True)
    m.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    if args.cmd == "mirror":
        return mirror(args.github, args.cnb, args.dry_run)
    try:
        out = info() if args.cmd == "info" else plan(args.data, args.notes)
    except Exception as exc:  # noqa: BLE001 —— 给发布脚本一句看得懂的话，不要整屏的堆栈
        print(f"出错了：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
