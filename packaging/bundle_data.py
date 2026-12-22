"""把 aramhex-data 的最新数据复制进安装包，并生成发布说明里的数据段落。

用法：python packaging/bundle_data.py <aramhex-data 仓库根目录> <输出目录> [--notes 输出.md] [--icons]

``--icons`` 会下载装备图标、英雄头像和海克斯图标。这些图片归 Riot Games 所有，只放进安装包，不提交到仓库。
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import shutil
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hexaram.data.icon_urls import (  # noqa: E402
    AUGMENT_LIST,
    AUGMENT_MAP,
    asset_url,
    champion_icon_url,
    icon_file_name,
)
from hexaram.data.source import BAND_NAMES, DataSource  # noqa: E402


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # GitHub 的 Windows 机器默认 cp1252，打印中文会报错
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("dest")
    ap.add_argument("--notes")
    ap.add_argument("--icons", action="store_true", help="同时下载装备、英雄、海克斯图标（失败的跳过）")
    ap.add_argument("--strict-icons", action="store_true",
                    help="英雄或海克斯图标缺得多时中止打包，避免自动更新把已有的图标更新没了")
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
        for name, (ok, total) in (("装备图标", bundle_items(src / "item_metadata.json", out_dir)),
                                  ("英雄头像", bundle_champions(src / "heroes.json", out_dir)),
                                  ("海克斯图标", bundle_augments(src / "augments.json", out_dir))):
            print(f"{name}：{ok}/{total}")
            if ok < total * 0.9:
                print(f"::warning::{name}只下载到 {ok}/{total}，缺的部分界面会用文字代替")
                if args.strict_icons and name != "装备图标":
                    raise SystemExit("图标不完整，先不打包。多半是图标站点暂时连不上，重新运行一次即可")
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
    (dest / "数据说明.txt").write_text(
        "本目录是打包时最新的海克斯大乱斗国服统计数据：\n"
        f"{info}\n\n"
        "来源：https://github.com/czgreat/aramhex-data\n"
        "协议：CC BY-NC 4.0（署名、非商业使用），协议全文见 LICENSE。\n",
        encoding="utf-8",
    )
    if args.notes:
        Path(args.notes).write_text(
            "\n### 自带数据\n"
            f"安装包里打包了一份对局数据：{info}。启动时直接读取，不需要联网。\n"
            "数据来源 github.com/czgreat/aramhex-data，协议 CC BY-NC 4.0，仅限非商业使用。\n",
            encoding="utf-8",
        )
    print(f"已打包 {len(files)} 个数据文件：{info}")
    print(f"TAG_SUFFIX=data{manifest.get('seq')}")
    print(f"DATA_PATCH={manifest.get('patch')}")
    return 0


ICON_PX = 128  # 界面里最大画到 72 逻辑像素，留出高分屏的余量


def fetch(url: str, tries: int = 3) -> bytes | None:
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "hex-aram-assistant"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            if exc.code in (403, 404):
                return None
        except (OSError, ValueError):
            pass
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


def save_all(jobs: dict[str, list[str]], out_dir: Path, px: int | None = ICON_PX) -> dict[str, str]:
    """jobs：键 → 候选地址，依次尝试。返回成功的键 → 实际用的地址。文件名与程序的图标缓存一致。"""

    def one(item: tuple[str, list[str]]) -> tuple[str, str] | None:
        key, urls = item
        for url in urls:
            data = fetch(url)
            if is_image(data):
                (out_dir / icon_file_name(url)).write_bytes(shrink(data, px) if px else data)
                return key, url
        return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(r for r in pool.map(one, jobs.items()) if r)


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}


def bundle_items(metadata: Path, out_dir: Path) -> tuple[int, int]:
    urls = sorted({v.get("icon") for v in _read(metadata).values() if v.get("icon")})
    return len(save_all({u: [u] for u in urls}, out_dir, px=None)), len(urls)


def bundle_champions(heroes: Path, out_dir: Path) -> tuple[int, int]:
    ids = sorted(_read(heroes), key=int)
    return len(save_all({i: [champion_icon_url(int(i))] for i in ids}, out_dir)), len(ids)


def bundle_augments(augments: Path, out_dir: Path) -> tuple[int, int]:
    """海克斯图标：先从客户端资源清单里查编号对应的图标路径，优先用大图，并写一份对照表给程序用。"""
    ids = set(_read(augments))
    raw = fetch(AUGMENT_LIST)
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
    done = save_all(jobs, out_dir)
    (out_dir / AUGMENT_MAP).write_text(json.dumps(dict(sorted(done.items())), indent=0), encoding="utf-8")
    return len(done), len(ids)


if __name__ == "__main__":
    raise SystemExit(main())
