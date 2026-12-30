"""把 aramhex-data 的最新数据复制进安装包，并生成发布说明里的数据段落。

用法：python packaging/bundle_data.py <aramhex-data 仓库根目录> <输出目录> [--notes 输出.md] [--icons] [--previous 目录]

``--icons`` 会下载装备图标、英雄头像、海克斯图标和海克斯的中文说明。这些归 Riot Games 所有，只放进安装包，不提交到仓库。
``--previous`` 是上一个版本的数据目录：游戏版本没变时图标直接用它里面的，不用再下载几百张；站点暂时连不上时也用它。
云顶的资料和图标由 ``bundle_tft.py`` 放进同一个目录。

放进安装包的文件名只能用英文：Velopack 1.2 生成增量包时打不开中文名的文件。
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import shutil
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from grandmaster.data.aram.augment_texts import MODE_FILE, STRINGS_FILE, read_texts  # noqa: E402
from grandmaster.data.aram.source import BAND_NAMES, DataSource  # noqa: E402
from grandmaster.data.bundled import AUGMENT_TEXTS  # noqa: E402
from grandmaster.data.icon_urls import (  # noqa: E402
    AUGMENT_LIST,
    AUGMENT_MAP,
    asset_url,
    champion_icon_url,
    game_file_url,
    icon_file_name,
)
from grandmaster.version import USER_AGENT  # noqa: E402


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # GitHub 的 Windows 机器默认 cp1252，打印中文会报错
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("dest")
    ap.add_argument("--notes")
    ap.add_argument("--icons", action="store_true", help="同时下载装备、英雄、海克斯图标和海克斯说明（失败的跳过）")
    ap.add_argument("--strict-icons", action="store_true",
                    help="英雄或海克斯图标缺得多时中止打包，避免自动更新把已有的图标更新没了")
    ap.add_argument("--previous", type=Path, help="上一个版本的数据目录，下载失败的图标从这里拿")
    ap.add_argument("--aramkit", type=Path, default=None, help="可选 ARAMKit 数据目录（含 stats.zip、resources-zh-CN.zip）")
    args = ap.parse_args()

    repo, dest = Path(args.repo), Path(args.dest)
    manifest = json.loads((repo / "latest.json").read_text(encoding="utf-8-sig"))
    src = repo / manifest["path"]
    files = DataSource.wanted_files(manifest, BAND_NAMES)
    if dest.exists():
        shutil.rmtree(dest)
    for rel in files:
        data = (src / rel).read_bytes()
        sha = (manifest["files"].get(rel) or {}).get("sha256")
        if sha and hashlib.sha256(data).hexdigest() != sha:
            raise SystemExit(f"{rel} 校验失败")
        out = dest / manifest["path"] / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
    (dest / "latest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    # 数据目录里也放一份清单，程序直接读取时能拿到更新序号
    (dest / manifest["path"] / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    if args.icons:
        out_dir = dest / "icons"
        out_dir.mkdir(parents=True, exist_ok=True)
        old = args.previous / "icons" if args.previous else None
        # 游戏版本没变，图标就不会变：上一版里有的不再下载，新出的照样下
        same = args.previous is not None and _read(args.previous / "latest.json").get("patch") == manifest.get("patch")
        for name, (ok, total) in (("装备图标", bundle_items(src / "item_metadata.json", out_dir, old, same)),
                                  ("英雄头像", bundle_champions(src / "heroes.json", out_dir, old, same)),
                                  ("海克斯图标", bundle_augments(src / "augments.json", out_dir, old, same))):
            print(f"{name}：{ok}/{total}")
            if ok < total * 0.9:
                print(f"::warning::{name}只下载到 {ok}/{total}，缺的部分界面会用文字代替")
                if args.strict_icons and name != "装备图标":
                    raise SystemExit("图标不完整，先不打包。多半是图标站点暂时连不上，重新运行一次即可")
        bundle_texts(src / "augments.json", dest, manifest["patch"], args.previous)
    aramkit_note = bundle_aramkit(args.aramkit, dest, manifest.get("patch"), args.previous)
    for name in ("LICENSE", "README.md"):
        if (repo / name).exists():
            shutil.copy2(repo / name, dest / name)

    meta = json.loads((src / "meta.json").read_text(encoding="utf-8-sig")) if (src / "meta.json").exists() else {}
    matches = (meta.get("matches") or {}).get("valid") or manifest.get("matches") or 0
    label = str(meta.get("label") or manifest.get("label") or manifest.get("patch", "")).replace(" · ", " ")
    snapshot = str(meta.get("snapshot_at") or manifest.get("snapshot_at") or "")[:10]
    info = (
        f"{label}，第 {manifest.get('seq')} 次更新，{int(matches) / 1e4:.0f} 万局，数据时间 {snapshot}"
    )
    extra_note = f"\n附加增强数据：{aramkit_note}\n" if aramkit_note else ""
    (dest / NOTE_FILE).write_text(
        "大乱斗：打包时最新的国服统计数据\n"
        f"{info}{extra_note}\n\n"
        "来源：https://github.com/czgreat/aramhex-data\n"
        "协议：CC BY-NC 4.0（署名、非商业使用），协议全文见 LICENSE。\n"
        "英雄头像、海克斯的图标和说明来自 CommunityDragon（https://www.communitydragon.org），内容归 Riot Games。\n",
        encoding="utf-8",
    )
    if args.notes:
        ak_md = f"\n- **大乱斗增强数据**：{aramkit_note}（来源 ARAMKit，提供分轮次海克斯、双卡协同、分槽位出装与流派出门装）" if aramkit_note else ""
        Path(args.notes).write_text(
            "\n### 自带数据\n"
            f"- **大乱斗**：{info}。来源 github.com/czgreat/aramhex-data，协议 CC BY-NC 4.0，仅限非商业使用{ak_md}\n",
            encoding="utf-8",
        )
    print(f"已打包 {len(files)} 个数据文件：{info}")
    print(f"TAG_SUFFIX=data{manifest.get('seq')}")
    print(f"DATA_PATCH={manifest.get('patch')}")
    return 0


ICON_PX = 128  # 界面里最大画到 72 逻辑像素，留出高分屏的余量
GIVE_UP = 32  # 八个线程一起下，这么多张连着失败就当站点连不上
NOTE_FILE = "DATA.txt"  # 数据从哪来、什么协议


def fetch(url: str, tries: int = 3) -> bytes | None:
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = resp.read()
                return gzip.decompress(data) if resp.headers.get("Content-Encoding") == "gzip" else data
        except urllib.error.HTTPError as exc:
            if exc.code in (403, 404):
                return None
        except (OSError, ValueError, HTTPException, EOFError):  # 后两个是下到一半断了
            if url.startswith("file:"):  # 本机文件没有就是没有，不用再试
                return None
        if k < tries - 1:
            time.sleep(1 + k)
    return None


def is_image(data: bytes | None) -> bool:
    return bool(data) and (data.startswith(b"\x89PNG") or data[:3] == b"\xff\xd8\xff")


def shrink(data: bytes, px: int) -> bytes:
    """缩小图片。没有透明度的存成 JPEG（体积是 PNG 的五分之一），有透明度的保持 PNG。"""
    from PIL import Image

    img = Image.open(io.BytesIO(data))
    img.load()
    alpha = "A" in img.getbands() or "transparency" in img.info
    img = img.convert("RGBA" if alpha else "RGB")
    if alpha and img.getextrema()[3][0] >= 250:
        img = img.convert("RGB")
        alpha = False
    if max(img.size) > px:
        img.thumbnail((px, px), Image.LANCZOS)
    buf = io.BytesIO()
    if alpha:
        img.save(buf, "PNG", optimize=True)
    else:
        img.save(buf, "JPEG", quality=88)
    return buf.getvalue()


def save_all(jobs: dict[str, list[str]], out_dir: Path, px: int | None = ICON_PX, previous: Path | None = None,
             reuse: bool = False) -> dict[str, str]:
    """jobs：键 → 候选地址，依次尝试，都下不到就用上一版安装包里的。返回成功的键 → 实际用的地址。

    reuse：反过来，上一版里有就不再下载。文件名与程序的图标缓存一致。
    """
    misses = 0  # 连着多少张没下到。站点连不上时不再一张张等到超时

    def download(url: str) -> bool:
        nonlocal misses
        data = fetch(url) if misses < GIVE_UP else None
        if not is_image(data):
            misses += 1
            return False
        misses = 0
        (out_dir / icon_file_name(url)).write_bytes(shrink(data, px) if px else data)
        return True

    def copy_old(url: str) -> bool:
        old = previous / icon_file_name(url) if previous else None
        if old is None or not old.exists():
            return False
        shutil.copy2(old, out_dir / old.name)
        return True

    def one(item: tuple[str, list[str]]) -> tuple[str, str] | None:
        key, urls = item
        for get in (copy_old, download) if reuse else (download, copy_old):
            for url in urls:
                if get(url):
                    return key, url
        return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(r for r in pool.map(one, jobs.items()) if r)


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}


def bundle_items(metadata: Path, out_dir: Path, previous: Path | None = None, reuse: bool = False) -> tuple[int, int]:
    urls = sorted({v.get("icon") for v in _read(metadata).values() if v.get("icon")})
    return len(save_all({u: [u] for u in urls}, out_dir, None, previous, reuse)), len(urls)


def bundle_champions(heroes: Path, out_dir: Path, previous: Path | None = None, reuse: bool = False) -> tuple[int, int]:
    ids = sorted(_read(heroes), key=int)
    return len(save_all({i: [champion_icon_url(int(i))] for i in ids}, out_dir, previous=previous, reuse=reuse)), len(ids)


def bundle_augments(augments: Path, out_dir: Path, previous: Path | None = None, reuse: bool = False) -> tuple[int, int]:
    """海克斯图标：先从客户端资源清单里查编号对应的图标路径，优先用大图，并写一份对照表给程序用。"""
    ids = set(_read(augments))
    known = _read(previous / AUGMENT_MAP) if previous else {}  # 上一版的对照表
    raw = None if reuse and ids <= known.keys() else fetch(AUGMENT_LIST)
    try:
        listing = json.loads(raw.decode("utf-8-sig")) if raw else []
    except ValueError:
        listing = []
    jobs = {}
    for entry in listing:
        key = str(entry.get("id"))
        small = asset_url(entry.get("augmentSmallIconPath") or "")
        if key in ids and small:
            large = small.replace("_small.", "_large.")
            jobs[key] = [large, small] if large != small else [small]
    if not jobs:  # 不用下清单，或者没下到：用上一版的对照表
        jobs = {key: [url] for key, url in known.items() if key in ids}
    done = save_all(jobs, out_dir, previous=previous, reuse=reuse)
    (out_dir / AUGMENT_MAP).write_text(json.dumps(dict(sorted(done.items())), indent=0), encoding="utf-8")
    return len(done), len(ids)


def bundle_texts(augments: Path, dest: Path, patch: str, previous: Path | None = None) -> None:
    """海克斯的中文说明，和统计数据用同一个游戏版本的文件，每次都重新拼。

    没有它不影响别的，所以拿不到也照样打包：上一版安装包里是同一个版本的就用那份，不是就不带，里面的数字可能已经改了。
    """
    names = {int(i): row["name"] for i, row in _read(augments).items()}
    out = {"patch": patch, "texts": {}}
    try:
        mode, strings = (json.loads(fetch(game_file_url(path, patch)) or b"") for path in (MODE_FILE, STRINGS_FILE))
        texts = read_texts(mode, strings["entries"], names)
    except (KeyError, TypeError, ValueError):  # 没下到的是空的，也读不成 JSON
        print(f"::warning::没拿到 {patch} 版本的海克斯说明，看看上一版安装包里有没有")
    else:
        out["texts"] = {str(i): texts.found[i] for i in sorted(texts.found)}
        print(f"海克斯说明：{len(texts.found)}/{len(names)}，其中 {len(texts.brief)} 个只有卡片上那段")
        if texts.missing:
            print("::warning::这些海克斯的说明拼不出来：" + "；".join(f"{names[i]}（{why}）" for i, why in texts.missing.items()))
    if not out["texts"]:
        out = _read(previous / AUGMENT_TEXTS) if previous else {}
        if out.get("patch") != patch:
            print("::warning::这个安装包不带海克斯说明")
            return
    (dest / AUGMENT_TEXTS).write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")


ARAMKIT_FILES = ("stats.zip", "resources-zh-CN.zip", "client-data-state.json")


def bundle_aramkit(explicit: Path | None, dest: Path, patch: str | None, previous: Path | None = None) -> str:
    """将 ARAMKit 统计包（纯英文文件名）放入 ``dest/aramkit/``；未显式传入且上一版同版本已有时自动沿用。"""
    import os

    env_dir = os.environ.get("GRANDMASTER_ARAMKIT_DIR")
    src = explicit or (Path(env_dir) if env_dir else None)
    if src is None and previous is not None and (previous / "aramkit" / "stats.zip").is_file():
        prev_state = _read(previous / "aramkit" / "client-data-state.json")
        if not patch or not prev_state.get("gameVersion") or prev_state.get("gameVersion") == patch:
            src = previous / "aramkit"
    if src is None:
        return ""
    if not (src / "stats.zip").is_file():
        raise SystemExit(f"ARAMKit 目录缺少 stats.zip：{src}")
    out_dir = dest / "aramkit"
    out_dir.mkdir(parents=True, exist_ok=True)
    copied = []
    for name in ARAMKIT_FILES:
        f = src / name
        if f.is_file():
            shutil.copy2(f, out_dir / name)
            copied.append(name)
    state = _read(out_dir / "client-data-state.json")
    ver = state.get("gameVersion") or patch or "unknown"
    matches = int(state.get("allMatches") or 0)
    date = str(state.get("dataDate") or state.get("updatedAtUtc") or "")[:10]
    parts = [f"{ver} ARAMKit"]
    if matches:
        parts.append(f"{matches / 1e4:.0f} 万局")
    if date:
        parts.append(f"数据时间 {date}")
    summary = "，".join(parts)
    print(f"已打包 ARAMKit 数据（{', '.join(copied)}）：{summary}")
    return summary


if __name__ == "__main__":
    raise SystemExit(main())
