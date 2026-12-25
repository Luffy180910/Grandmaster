"""算这次发布的版本号和更新说明，release.yml 的第一步。

用法：python packaging/release_plan.py          在 GitHub 上运行，结果写进 $GITHUB_OUTPUT
      python packaging/release_plan.py --show   看看攒了哪些改动，现在发布会是哪个版本

版本号不用手动改。每个改动在 changes/ 里放一个说明文件，已经发布的版本里没有的，就是这次的变化：有就把「次」加 1，
没有就只换数据期数。几个对话同时改代码，各写各的说明文件，不会撞。

- main：有没发布的改动就先攒着，手动运行才正式发布；没有攒着的，有了新一期数据会自动发
- trial：试用版，版本号是下一个「次」加上 -trial.<第几次运行>，比已经发布的都新，比下一个正式版旧
- 其他分支：演练，照样打包，但不发布
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tomllib
import urllib.request
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from grandmaster.system.update_sources import GITHUB_RELEASES  # noqa: E402
from grandmaster.version import TRIAL_MARK, version_key  # noqa: E402

LATEST_DATA = "https://raw.githubusercontent.com/czgreat/aramhex-data/main/latest.json"
CHANGES = "changes"
PUBLISH = "gh workflow run release.yml --ref main"
PLACE = "<!-- 这一版的变化 -->"  # RELEASE_NOTES.md 里的这一行换成下面生成的内容
HISTORY = 8  # 说明里列前几个版本的变化
NOTHING_NEW = "只更新了对局数据，功能和上一个版本一样。"
TRIAL_INTRO = f"""## 试用版

给作者试新功能用的，还没有正式发布，可能有毛病。普通使用者请下载[最新的正式版]({GITHUB_RELEASES}/latest)。

### 这次试什么
"""


class PlanError(RuntimeError):
    pass


def git(*args: str, ok: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess:
    done = subprocess.run(["git", "-c", "core.quotepath=off", *args], cwd=ROOT, capture_output=True, encoding="utf-8")
    if done.returncode not in ok:
        raise PlanError(f"git {' '.join(args)} 失败：{done.stderr.strip()}")
    return done


def published() -> list[str]:
    """已经发布的正式版标签，旧的在前。"""
    tags = [t for t in git("tag", "--list", "v*").stdout.split() if t[1:].replace(".", "").isdigit() and t.count(".") == 2]
    return sorted(tags, key=lambda t: version_key(t[1:]))


def notes_at(ref: str) -> set[str]:
    """某个版本里有哪些说明文件。"""
    names = git("ls-tree", "-r", "--name-only", ref, "--", f"{CHANGES}/").stdout.splitlines()
    return {n for n in names if n.endswith(".md") and Path(n).name != "README.md"}


def read_note(ref: str, name: str) -> tuple[str, str]:
    """（第一行的一句话，后面的细节）"""
    title, _, details = git("show", f"{ref}:{name}").stdout.strip().partition("\n")
    return title.strip().lstrip("#").strip().strip("*").strip(), details.strip()


def minor(version: str) -> tuple[int, int]:
    return version_key(version)[:2]


@dataclass(frozen=True)
class Plan:
    kind: str  # release | trial | rehearsal
    build: bool
    held: bool  # 有没发布的改动，先攒着，等手动运行
    number: str  # 主.次，后面由 CI 接上数据期数
    suffix: str  # 试用版是 -trial.<第几次运行>
    follow: bool  # 正式版发布以后，要不要接在试用版后面
    notes: str


def make_plan(kind: str, seq: int, run: int = 0, forced: bool = False) -> Plan:
    tags = published()
    seen: set[str] = set()
    history: dict[tuple[int, int], list[str]] = {}
    for tag in tags:
        for name in sorted(notes_at(tag) - seen):
            history.setdefault(minor(tag[1:]), []).append(read_note(tag, name)[0])
        seen |= notes_at(tag)
    fresh = sorted(notes_at("HEAD") - seen)

    declared = minor(tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"])
    last = minor(tags[-1][1:]) if tags else (0, 0)
    number = max(declared, (last[0], last[1] + 1) if tags and (fresh or kind == "trial") else last)
    text = f"{number[0]}.{number[1]}"
    held = kind == "release" and number != last and not forced  # 新一期数据也等着：打包用的是现在的代码，会把攒着的带出去
    build = not held and (forced or kind != "release" or f"v{text}.{seq}" not in tags)

    if kind == "trial":
        if tags and git("merge-base", "--is-ancestor", tags[-1], "HEAD", ok=(0, 1)).returncode:
            raise PlanError(f"这个分支里还没有已经发布的 {tags[-1]}：先把 main 合进来再推，不然试用版会缺功能")
        if not fresh:
            say("warning", f"{CHANGES}/ 里没有新的说明，看不出这次试什么")
    elif held:
        say("notice", f"有没发布的改动，先攒着，这次不发。要发布时运行：{PUBLISH}")
    elif tags and not fresh and git("diff", "--quiet", tags[-1], "HEAD", "--", "src", ok=(0, 1)).returncode:
        say("notice", f"代码改过，但 {CHANGES}/ 里没有新的说明：不单独发新版本，跟着下一期数据一起发。使用者看得出变化的话要补一个")
    return Plan(kind, build, held, text, f"{TRIAL_MARK}{run}" if kind == "trial" else "", kind == "release" and not trial_pending(),
                write_notes(kind, [read_note("HEAD", n) for n in fresh], history))


def trial_pending() -> bool:
    """试用版里还有没有没发布的改动。有的话，试用的人先不换到正式版，不然正在试的功能会突然不见。"""
    branch = "origin/trial"
    if git("rev-parse", "--verify", "--quiet", branch, ok=(0, 1)).returncode:
        return False
    if not notes_at(branch) - notes_at("HEAD"):
        return False
    return bool(git("log", "--no-merges", "--format=%h", f"HEAD..{branch}").stdout.strip())


def write_notes(kind: str, fresh: list[tuple[str, str]], history: dict[tuple[int, int], list[str]]) -> str:
    changes = "\n\n".join(f"**{title}**" + (f"\n{details}" if details else "") for title, details in fresh)
    if kind == "trial":
        return TRIAL_INTRO + (changes or "没有写。") + "\n"
    older = [f"{a}.{b} 的变化：{'；'.join(titles)}。" for (a, b), titles in sorted(history.items(), reverse=True)[:HISTORY]]
    template = (ROOT / "packaging" / "RELEASE_NOTES.md").read_text(encoding="utf-8")
    if template.count(PLACE) != 1:
        raise PlanError(f"RELEASE_NOTES.md 里要有一行 {PLACE}")
    return template.replace(PLACE, "\n\n".join([changes or NOTHING_NEW, *older]))


def say(level: str, text: str) -> None:
    print(f"::{level}::{text}", file=sys.stderr, flush=True)


def kind_of(ref: str) -> str:
    return {"refs/heads/main": "release", "refs/heads/trial": "trial"}.get(ref, "rehearsal")


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", action="store_true")
    args = ap.parse_args(argv)
    try:
        with urllib.request.urlopen(LATEST_DATA, timeout=30) as resp:
            seq = int(json.loads(resp.read().decode("utf-8-sig"))["seq"])
        kind = "release" if args.show else kind_of(os.environ.get("GITHUB_REF", ""))
        plan = make_plan(kind, seq, int(os.environ.get("GITHUB_RUN_NUMBER") or 0),
                         os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch")
    except (PlanError, OSError, ValueError, KeyError) as exc:
        say("error", str(exc))
        return 1
    version = f"{plan.number}.{seq}{plan.suffix}"
    idle = f"先攒着，要发布时运行：{PUBLISH}" if plan.held else "已经发布过，不会再发"
    if args.show:
        print(f"版本号 {version}，" + ("要发布" if plan.build else idle) + "\n\n" + plan.notes)
        return 0
    print({"release": "正式版", "trial": "试用版", "rehearsal": "演练"}[plan.kind], version + ("" if plan.build else f"，{idle}"))
    end = "GRANDMASTER_END_OF_NOTES"
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
        f.write(f"kind={plan.kind}\nbuild={int(plan.build)}\nnumber={plan.number}\nsuffix={plan.suffix}\n"
                f"follow={int(plan.follow)}\nnotes<<{end}\n{plan.notes}\n{end}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
