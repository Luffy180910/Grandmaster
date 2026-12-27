"""把作者在软件里记下、传到私有仓库的问题取回来分析。每个文件是什么见 docs/dev/feedback.md。

用法：python tools/get_feedback.py <存到哪个目录> [--repo 仓库]

令牌放在环境变量 CNB_FEEDBACK_TOKEN 里，或者软件自己存的那个文件里。取过的不再下，只更新说明。
"""

from __future__ import annotations

import argparse
import io
import os
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from grandmaster.config import Settings, app_config_dir  # noqa: E402
from grandmaster.data.feedback.cloud import Cloud, CloudError  # noqa: E402

NOTE = "说明.md"


def find_token() -> str:
    try:
        saved = (app_config_dir() / "cnb-token.txt").read_text(encoding="utf-8")
    except OSError:
        saved = ""
    return (os.environ.get("CNB_FEEDBACK_TOKEN") or saved).strip()


def fetch(cloud: Cloud, out: Path) -> list[Path]:
    """返回这次新下的。先解压到旁边再改名，断了下次会重新下。"""
    new = []
    for release in cloud.listing():
        tag = str(release["tag_name"])
        folder = out / Path(tag).name
        if not folder.exists():
            draft = out / f"{folder.name}.part"
            with zipfile.ZipFile(io.BytesIO(cloud.download(tag, f"{tag}.zip"))) as package:
                package.extractall(draft)
            draft.rename(folder)
            new.append(folder)
        (folder / NOTE).write_text(f"# {release.get('name') or tag}\n\n{release.get('body') or ''}\n", encoding="utf-8")
    return new


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("out", type=Path)
    parser.add_argument("--repo", default=Settings().feedback_repo)
    args = parser.parse_args(argv)
    if args.out.resolve().is_relative_to(ROOT):
        print("截图里有别人的名字，这个仓库是公开的，不要放在里面。换一个目录，例如 ../grandmaster-feedback", file=sys.stderr)
        return 1
    args.out.mkdir(parents=True, exist_ok=True)
    try:
        new = fetch(Cloud(args.repo, find_token()), args.out)
    except CloudError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"新下了 {len(new)} 个，放在 {args.out}")
    for folder in new:
        print(f"  {folder.name}  {(folder / NOTE).read_text(encoding='utf-8').splitlines()[0][2:]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
