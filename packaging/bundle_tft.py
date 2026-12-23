"""把云顶数据放进安装包：国服资料、tftstats 的统计数据，以及弈子和装备图标。

用法：python packaging/bundle_tft.py <tftstats-site 仓库根目录> <安装包的 data 目录> [--notes 发布说明.md]

- 统计数据和图标来自 github.com/carsonhu/tftstats-site，已征得作者同意；只带程序用到的（最新版本、
  三个服合计，大师以上、宗师以上、王者各一份），不带按大区和旧版本分的。
- 中文名和效果来自国服官网资料站，打包时下载。
- 都只放进安装包，不提交到仓库。
"""

from __future__ import annotations

import argparse
import io
import sys
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "packaging")]

from bundle_data import shrink  # noqa: E402

from hexaram.data.icon_urls import icon_file_name  # noqa: E402
from hexaram.data.tft import Catalog, TftDataError, TftSource  # noqa: E402
from hexaram.data.tft.stats import StatsFormatError, TftStats  # noqa: E402
from hexaram.data.tft.stats_source import BASE_URL, StatsSource, StatsUnavailable  # noqa: E402

FRAMES = {3: "Radiant", 6: "Artifact"}  # 装备类别 → 边框。原图标不带边框，光明版和普通版看起来一样


class RepoFiles:
    """用本地克隆代替网站，这样打包和联网更新走同一套下载、检查的代码。"""

    def __init__(self, repo: Path) -> None:
        self.repo = repo

    def get(self, url: str, timeout=None):
        path = self.repo / "data" / url.removeprefix(BASE_URL)
        return SimpleNamespace(status_code=200, content=path.read_bytes()) if path.is_file() else SimpleNamespace(status_code=404)


def fetch_catalog(dest: Path, session=None, waits=(10, 30, 60, 120)) -> Catalog:
    """GitHub 的机器在海外，连国服资料站偶尔会超时，多试几次。"""
    source = TftSource(dest, session, timeout=(15.0, 60.0))
    for wait in (*waits, None):
        try:
            return source.sync().catalog
        except TftDataError as exc:
            print(f"云顶资料下载失败：{exc}", flush=True)
            if wait is None:
                raise SystemExit("云顶资料下载不到，先不打包。多半是资料站暂时连不上，重新运行一次即可") from exc
            time.sleep(wait)
    raise AssertionError


def bundle_icons(repo: Path, catalog: Catalog, out_dir: Path) -> tuple[int, int]:
    from PIL import Image

    def framed(data: bytes, frame: Path) -> bytes:
        icon, top = Image.open(io.BytesIO(data)).convert("RGBA"), Image.open(frame).convert("RGBA")
        inner = round(top.width * 0.82)
        canvas = Image.new("RGBA", top.size, (0, 0, 0, 0))
        canvas.paste(icon.resize((inner, inner), Image.LANCZOS), ((top.width - inner) // 2,) * 2)
        buf = io.BytesIO()
        Image.alpha_composite(canvas, top).save(buf, "PNG")
        return buf.getvalue()

    out_dir.mkdir(parents=True, exist_ok=True)
    done: set[str] = set()
    for folder, find in (("champions", catalog.unit), ("items", catalog.item)):
        for path in sorted((repo / "icons" / folder).glob("*.png")):
            row = find(path.stem)
            if row is None or not row.icon:
                continue
            data = path.read_bytes()
            frame = repo / "icons" / "frames" / f"{FRAMES.get(getattr(row, 'kind', 0), '')}.png"
            if frame.is_file():
                data = framed(data, frame)
            (out_dir / icon_file_name(row.icon)).write_bytes(shrink(data, 96))
            done.add(row.icon)
    wanted = {r.icon for r in (*catalog.units.values(), *catalog.items.values()) if r.icon}
    return len(done), len(wanted)


def bundle(repo: Path, dest: Path, session=None, waits=(10, 30, 60, 120)) -> tuple[Catalog, dict[str, TftStats]]:
    catalog = fetch_catalog(dest / "tft", session, waits)
    try:
        stats = StatsSource(dest / "tft" / "stats", RepoFiles(repo)).sync(catalog)
    except (StatsUnavailable, StatsFormatError) as exc:
        stats = {}  # 例如国服先换了赛季。已经装过的人本地还有数据，不值得为这个停掉大乱斗的更新
        print(f"::warning::这个安装包不带云顶统计：{exc}")
    ok, total = bundle_icons(repo, catalog, dest / "icons")
    print(f"云顶图标：{ok}/{total}")
    (dest / "tft" / "数据说明.txt").write_text(
        f"云顶资料：{catalog.describe()}\n来源：国服官网 lol.qq.com/tft，内容归腾讯和 Riot Games。\n\n"
        + "".join(f"云顶统计：{s.describe()}\n" for s in stats.values())
        + "来源：https://github.com/carsonhu/tftstats-site（stats.tftsimulator.app），已征得作者同意。\n"
        "统计用 Riot 官方接口收集韩服、欧服、美服的高分段排位，不含国服。\n",
        encoding="utf-8",
    )
    return catalog, stats


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # GitHub 的 Windows 机器默认 cp1252，打印中文会报错
    ap = argparse.ArgumentParser()
    ap.add_argument("repo", type=Path)
    ap.add_argument("dest", type=Path)
    ap.add_argument("--notes", type=Path, help="在这个文件后面加一段云顶数据的说明")
    args = ap.parse_args()
    catalog, stats = bundle(args.repo, args.dest)
    print(f"已打包云顶数据：{catalog.describe()}")
    for s in stats.values():
        print(f"  {s.describe()}")
    if args.notes and stats:
        with args.notes.open("a", encoding="utf-8") as f:
            first = next(iter(stats.values()))
            f.write(f"\n云顶也带了一份：{first.patch} 版本，" + "、".join(f"{s.rank_label} {s.games:,} 局" for s in stats.values())
                    + f"，更新于 {first.updated[:10]}。"
                    "来源 github.com/carsonhu/tftstats-site，已征得作者同意。\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
