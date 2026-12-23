"""采集一段时间，把结果写进输出目录。可以反复运行，每次接着上次的继续攒。

用法（密钥从环境变量 ``RIOT_API_KEY`` 读，不要写在命令行里）::

    python -m tools.tft_collect --out stats --minutes 90

输出目录里：

- ``latest.json``           给程序下载的统计数据
- ``state-<版本>.json.gz``  累计的计数和收过的对局编号，下次接着用

``patches.json`` 写着每个版本从哪天开始算：避开上线那一两天，各大区更新时间不一样。接口不告诉一局是哪个版本，
只能看时间，所以**每次云顶出新版本都要在里面加一行**；忘了加时，满 20 天会自动停采，免得把两个版本混在一起。
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import random
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from hexaram.data.tft import TftSource
from tools.tft_collect.riot import REGIONS, KeyRejected, OutOfTime, Region, RiotClient, Unavailable
from tools.tft_collect.tally import Tally

PATCHES = Path(__file__).with_name("patches.json")
OPEN_PATCH_DAYS = 20


@dataclass(frozen=True)
class Window:
    patch: str
    start: datetime
    end: datetime


def current_window(now: datetime, patches: list[dict]) -> Window | None:
    """现在该采哪个版本；正在换版本、或者补丁表过期时返回 ``None``。"""
    for p in patches:
        start = datetime.fromisoformat(p["from"].replace("Z", "+00:00"))
        end = datetime.fromisoformat(p["to"].replace("Z", "+00:00")) if p.get("to") else start + timedelta(days=OPEN_PATCH_DAYS)
        if start <= now < end:
            return Window(p["patch"], start, end)
    return None


def collect_region(client: RiotClient, region: Region, tally: Tally, window: Window, lock: threading.Lock,
                   log=print, rng: random.Random | None = None) -> int:
    """采一个大区，直到时间用完。返回收进了多少局。"""
    start, end = int(window.start.timestamp()), int(window.end.timestamp())
    added = skipped = 0
    try:
        players = client.ladder(region)
        (rng or random.Random()).shuffle(players)  # 每次从不同的人开始，不会总是采同一批
        log(f"{region.name}：大师以上 {len(players)} 人")
        for puuid in players:
            try:
                ids = client.match_ids(region, puuid, start, end)
            except Unavailable:
                skipped += 1
                continue
            for match_id in ids:
                with lock:
                    if tally.seen(match_id):
                        continue
                try:
                    match = client.match(region, match_id)
                except Unavailable:
                    skipped += 1
                    continue
                if match is not None:
                    with lock:
                        added += tally.add(match_id, match, start * 1000, end * 1000)
    except OutOfTime:
        pass
    except Unavailable as exc:
        log(f"{region.name}：天梯读不到（{exc}），这次跳过")
    log(f"{region.name}：新收 {added} 局，跳过 {skipped} 次失败的请求")
    return added


def run(key: str, out: Path, minutes: float, catalog, now: datetime | None = None, session=None, log=print) -> int:
    now = now or datetime.now(timezone.utc)
    window = current_window(now, json.loads(PATCHES.read_text(encoding="utf-8")))
    if window is None:
        log("现在不采集：正在换版本，或者 tools/tft_collect/patches.json 该加新版本了")
        return 0
    state_file = out / f"state-{window.patch}.json.gz"
    state = json.loads(gzip.decompress(state_file.read_bytes())) if state_file.exists() else None
    tally = Tally(catalog, window.patch, state)
    log(f"采集 {window.patch}，已有 {tally.state['games']:,} 局，这次最多 {minutes:g} 分钟")

    deadline = time.monotonic() + minutes * 60
    lock, rejected = threading.Lock(), []

    def job(region: Region) -> None:
        try:
            collect_region(RiotClient(key, deadline, session), region, tally, window, lock, log)
        except KeyRejected as exc:
            rejected.append(str(exc))

    threads = [threading.Thread(target=job, args=(r,), name=r.name) for r in REGIONS]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    if tally.state["games"]:
        out.mkdir(parents=True, exist_ok=True)
        for old in out.glob("state-*.json.gz"):
            if old != state_file:
                old.unlink()  # 只留当前版本的
        state_file.write_bytes(gzip.compress(_dump(tally.state), mtime=0))
        (out / "latest.json").write_bytes(_dump(tally.publish(now.strftime("%Y-%m-%d %H:%M UTC"))))
    log(f"一共 {tally.state['games']:,} 局、{tally.state['boards']:,} 个盘面：{tally.state['regions']}")
    if rejected:
        log(rejected[0])
        return 1
    return 0


def _dump(data: dict) -> bytes:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(prog="tft_collect")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--minutes", type=float, default=90)
    ap.add_argument("--catalog", type=Path, help="云顶资料的缓存目录；不给就现下载")
    args = ap.parse_args()
    key = os.environ.get("RIOT_API_KEY", "").strip()
    if not key:
        print("没有设置环境变量 RIOT_API_KEY", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory() as tmp:
        source = TftSource(args.catalog or tmp)
        catalog = source.load() or source.sync().catalog
    return run(key, args.out, args.minutes, catalog)


if __name__ == "__main__":
    raise SystemExit(main())
