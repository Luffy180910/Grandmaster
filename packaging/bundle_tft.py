"""把云顶的资料、统计和图标放进安装包，装好不联网就能用。

用法：python packaging/bundle_tft.py <数据目录> [--tftstats 仓库目录] [--previous 目录] [--notes 输出.md]

数据目录就是 ``bundle_data.py`` 的输出目录，要在它之后运行（它会先清空目录）。放进去的有：

- ``tft/<赛季-版本>/*.js``：弈子、羁绊、装备、海克斯的资料，来自国服官网，和程序自己下载的缓存一个格式；
- ``tft/stats/``：阵容和装备的统计，来自 ``--tftstats``（github.com/carsonhu/tftstats-site 的本地克隆，已征得作者同意）。
  只带程序用到的：最新版本、三个服合计，大师以上、宗师以上、王者各一份；
- ``icons/``：弈子、装备、海克斯的图标，和大乱斗的图标放在一起。

``--previous`` 是上一个版本的数据目录。GitHub 的机器在海外，连腾讯偶尔会超时，下不到的就用上一版里的，
不会因为云顶拖住大乱斗的更新。这些内容归 Riot Games、腾讯和 tftstats 作者所有，只放进安装包，不提交到仓库。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from bundle_data import NOTE_FILE, save_all

from grandmaster.data.tft import Catalog, TftDataError, TftSource
from grandmaster.data.tft.cdragon import CDRAGON_FILE, fetch_cdragon_set, load_cdragon, trim_cdragon_payload
from grandmaster.data.tft.source import load_catalog
from grandmaster.data.tft.stats import SOURCE_LABEL, StatsFormatError
from grandmaster.data.tft.stats_source import BASE_URL, ByRank, StatsSource, StatsUnavailable
from grandmaster.vision.tft.embedder import MODEL_FILE, MODEL_MIRROR_URL, MODEL_SHA256, MODEL_URL

UNIT_PX, ITEM_PX, AUGMENT_PX, TRAIT_PX = 128, 72, 80, 48  # 界面与零 OCR 羁绊模板留出高分屏余量
WAITS = (1, 3, 10)  # 没下载下来，隔几秒再试。多半是超时，已经等了十几秒，不用再等很久


class RepoFiles:
    """用本地克隆代替 tftstats 的网站，这样打包和程序联网更新走同一套检查和解析。"""

    def __init__(self, repo: Path) -> None:
        self.repo = repo

    def get(self, url: str, timeout=None):
        path = self.repo / "data" / url.removeprefix(BASE_URL)
        return SimpleNamespace(status_code=200, content=path.read_bytes()) if path.is_file() else SimpleNamespace(status_code=404)


def bundle_catalog(dest: Path, previous: Path | None, session=None) -> Catalog:
    source = TftSource(dest / "tft", session, timeout=(15.0, 60.0))
    for wait in (*WAITS, None):
        try:
            return source.sync().catalog
        except (TftDataError, OSError) as exc:
            print(f"云顶资料下载失败：{exc}", flush=True)
            if wait is not None:
                time.sleep(wait)
    if previous and (previous / "tft").is_dir():
        shutil.copytree(previous / "tft", dest / "tft", dirs_exist_ok=True, ignore=shutil.ignore_patterns("stats"))
    catalog = source.load()  # 用程序自己的读法再读一遍，确认放进去的能用
    if catalog is None:
        raise SystemExit("没有云顶资料，先不打包。多半是腾讯的站点暂时连不上，重新运行一次即可")
    print("::warning::云顶资料下载失败，沿用上一版安装包里的")
    return catalog


def bundle_stats(repo: Path, dest: Path, previous: Path | None, catalog: Catalog) -> ByRank:
    folder = dest / "tft" / "stats"
    source = StatsSource(folder, RepoFiles(repo))
    try:
        return source.sync(catalog)
    except (StatsUnavailable, StatsFormatError, OSError) as exc:  # 例如国服先换了赛季
        print(f"::warning::云顶统计用不了，看看上一版安装包里的行不行：{exc}")
    if previous and (previous / "tft" / "stats").is_dir():
        shutil.copytree(previous / "tft" / "stats", folder, dirs_exist_ok=True)
    stats = source.load(catalog)
    if not stats:
        print("::warning::这个安装包不带云顶统计，程序第一次打开云顶时会自己下载")
        shutil.rmtree(folder, ignore_errors=True)
    return stats


def bundle_icons(dest: Path, previous: Path | None, catalog: Catalog) -> None:
    out_dir = dest / "icons"
    out_dir.mkdir(parents=True, exist_ok=True)
    # 版本没变，图标就不会变：直接用上一版里的，不用再下载几百张。0.16 里是另一套 64 像素的，不沿用（那时还没有 DATA.txt）
    old = load_catalog(previous / "tft") if previous and (previous / NOTE_FILE).exists() else None
    same = old is not None and (old.set_no, old.patch) == (catalog.set_no, catalog.patch)
    for name, rows, px in (("弈子头像", catalog.units, UNIT_PX), ("云顶装备图标", catalog.items, ITEM_PX),
                           ("云顶海克斯图标", catalog.augments, AUGMENT_PX), ("云顶羁绊图标", catalog.traits, TRAIT_PX)):
        urls = sorted({r.icon for r in rows.values() if r.icon})
        ok = len(save_all({u: [u] for u in urls}, out_dir, px, previous / "icons" if previous else None, reuse=same))
        print(f"{name}：{ok}/{len(urls)}")
        if ok < len(urls) * 0.9:
            raise SystemExit(f"{name}不完整，先不打包。多半是腾讯的站点暂时连不上，重新运行一次即可")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def bundle_vision_model(dest: Path, previous: Path | None, session=None) -> Path | None:
    """把量化 DINOv2-small ONNX 模型放进 data/tft/models/，优先复用上一版或本机缓存，校验 SHA-256。"""
    target = dest / "tft" / "models" / MODEL_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    candidates = [
        previous / "tft" / "models" / MODEL_FILE if previous else None,
        Path(env) if (env := os.environ.get("GRANDMASTER_TFT_VISION_MODEL")) else None,
        Path.home() / "Library" / "Caches" / "grandmaster-pack" / "models" / MODEL_FILE,
    ]
    for src in candidates:
        if src is not None and src.is_file() and _sha256(src) == MODEL_SHA256:
            shutil.copy2(src, target)
            print(f"云顶视觉模型：复用 {src.name}（{target.stat().st_size / 1e6:.1f} MB）")
            return target
    if session is None:
        import requests

        session = requests.Session()
    tmp = target.with_suffix(".onnx.part")
    for url in (MODEL_URL, MODEL_MIRROR_URL):
        try:
            with session.get(url, stream=True, timeout=(15.0, 120.0)) as resp:
                if getattr(resp, "status_code", 200) != 200:
                    continue
                h = hashlib.sha256()
                with tmp.open("wb") as f:
                    for chunk in resp.iter_content(1 << 18):
                        if chunk:
                            f.write(chunk)
                            h.update(chunk)
                if h.hexdigest() == MODEL_SHA256:
                    os.replace(tmp, target)
                    print(f"云顶视觉模型：已下载 {MODEL_FILE}（{target.stat().st_size / 1e6:.1f} MB）")
                    return target
                tmp.unlink(missing_ok=True)
        except Exception as exc:
            tmp.unlink(missing_ok=True)
            print(f"云顶视觉模型下载失败（{url}）：{exc}", flush=True)
    print("::warning::未能获取云顶视觉模型，打包继续但棋盘 3D 视觉检索将不可用")
    return None


def bundle_cdragon(dest: Path, previous: Path | None, catalog: Catalog, session=None) -> Path | None:
    """把当季精简 CommunityDragon 结构化数据（~190 KB）放入 ``data/tft/cdragon.json``，离线供模拟器校准。"""
    if not catalog.set_no:
        return None
    target = dest / "tft" / CDRAGON_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    old = load_catalog(previous / "tft") if previous and (previous / NOTE_FILE).exists() else None
    same = old is not None and (old.set_no, old.patch) == (catalog.set_no, catalog.patch)
    prev_cd = previous / "tft" / CDRAGON_FILE if previous else None
    if same and prev_cd is not None and load_cdragon(prev_cd, catalog.set_no) is not None:
        shutil.copy2(prev_cd, target)
        print(f"云顶 CDragon 结构化数据：复用上一版（{target.stat().st_size / 1024:.0f} KB）")
        return target
    local_full = Path(__file__).resolve().parents[1] / "data" / "cdragon" / f"s{catalog.set_no}" / f"s{catalog.set_no}_full.json"
    trimmed = None
    if local_full.is_file():
        try:
            trimmed = trim_cdragon_payload(json.loads(local_full.read_text(encoding="utf-8")), catalog.set_no)
        except (OSError, ValueError):
            trimmed = None
    if trimmed is None:
        trimmed = fetch_cdragon_set(catalog.set_no, session=session)
    if trimmed is not None:
        target.write_text(json.dumps(trimmed, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(
            f"云顶 CDragon 结构化数据：S{catalog.set_no} "
            f"{len(trimmed['units'])} 弈子 / {len(trimmed['traits'])} 羁绊 / {len(trimmed['items'])} 装备 / {len(trimmed['augments'])} 海克斯"
            f"（{target.stat().st_size / 1024:.0f} KB）"
        )
        return target
    if prev_cd is not None and load_cdragon(prev_cd, catalog.set_no) is not None:
        shutil.copy2(prev_cd, target)
        print("::warning::CommunityDragon 拉取失败，沿用上一版安装包里的 cdragon.json")
        return target
    return None


def bundle_vision_gallery(dest: Path, catalog: Catalog) -> Path | None:
    """把仓库内预置的脱敏同赛季 3D 视觉特征底库（gallery_s<赛季>.npz）打进安装包。"""
    if not catalog.set_no:
        return None
    src = Path(__file__).resolve().parents[1] / "src" / "grandmaster" / "data" / "tft" / f"gallery_s{catalog.set_no}.npz"
    if not src.is_file():
        return None
    target = dest / "tft" / "vision" / src.name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, target)
    print(f"云顶视觉底库：已内置 {src.name}（{target.stat().st_size / 1e6:.2f} MB）")
    return target


def main(argv: list[str] | None = None, session=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # GitHub 的 Windows 机器默认 cp1252，打印中文会报错
    ap = argparse.ArgumentParser()
    ap.add_argument("dest", type=Path)
    ap.add_argument("--tftstats", type=Path, help="tftstats-site 的本地克隆，不给就不带统计")
    ap.add_argument("--previous", type=Path, help="上一个版本的数据目录，下载失败时从这里拿")
    ap.add_argument("--notes", type=Path, help="把说明加到这个文件末尾")
    args = ap.parse_args(argv)

    catalog = bundle_catalog(args.dest, args.previous, session)
    bundle_cdragon(args.dest, args.previous, catalog, session)
    bundle_icons(args.dest, args.previous, catalog)
    bundle_vision_model(args.dest, args.previous, session)
    bundle_vision_gallery(args.dest, catalog)
    stats = bundle_stats(args.tftstats, args.dest, args.previous, catalog) if args.tftstats else {}

    info = f"S{catalog.set_no} 的弈子、装备、海克斯资料和图标（{catalog.patch} 版本，更新于 {catalog.updated[:10]}）"
    ranked = ""
    if stats:
        first = next(iter(stats.values()))
        ranked = (f"{first.patch} 版本的阵容和装备统计（更新于 {first.updated[:10]}）："
                  + "、".join(f"{s.rank_label} {s.games:,} 局" for s in stats.values()))
    with (args.dest / NOTE_FILE).open("a", encoding="utf-8") as f:
        f.write(f"\n云顶：{info}\n来源：国服官网 lol.qq.com/tft，内容归腾讯和 Riot Games\n")
        if ranked:
            f.write(f"统计：{ranked}。韩服、欧服、美服的排位，不含国服\n来源：{SOURCE_LABEL}，"
                    "https://github.com/carsonhu/tftstats-site，已征得作者同意\n")
    if args.notes:
        with args.notes.open("a", encoding="utf-8") as f:
            f.write(f"- **云顶**：{info}" + (f"，{ranked}。统计来自 {SOURCE_LABEL}，已征得作者同意" if ranked else "") + "\n")
            f.write("\n启动时直接读取安装包里的数据，不需要联网。\n")
    print(f"已打包云顶：{info}" + (f"；{ranked}" if ranked else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
