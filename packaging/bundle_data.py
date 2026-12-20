"""把 aramhex-data 的最新数据复制进安装包，并生成发布说明里的数据段落。

用法：python packaging/bundle_data.py <aramhex-data 仓库根目录> <输出目录> [--notes 输出.md]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hexaram.data.source import BAND_NAMES, DataSource  # noqa: E402


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # GitHub 的 Windows 机器默认 cp1252，打印中文会报错
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("dest")
    ap.add_argument("--notes")
    ap.add_argument("--icons", action="store_true", help="同时下载装备图标（失败的跳过）")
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
    icons_ok = 0
    if args.icons:
        icons_ok = bundle_icons(src / "item_metadata.json", dest / "icons")
        print(f"装备图标：{icons_ok} 个")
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


def bundle_icons(metadata: Path, out_dir: Path) -> int:
    """下载装备图标，文件名与程序的图标缓存一致（URL 的 SHA-1）。"""
    if not metadata.exists():
        return 0
    urls = sorted({v.get("icon") for v in json.loads(metadata.read_text(encoding="utf-8-sig")).values() if v.get("icon")})
    out_dir.mkdir(parents=True, exist_ok=True)

    def fetch(url: str) -> bool:
        target = out_dir / (hashlib.sha1(url.encode("utf-8")).hexdigest() + ".png")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "hex-aram-assistant"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = resp.read()
        except Exception:
            return False
        if not data.startswith(b"\x89PNG") and not data[:3] == b"\xff\xd8\xff":
            return False
        target.write_bytes(data)
        return True

    with ThreadPoolExecutor(max_workers=8) as pool:
        return sum(pool.map(fetch, urls))


if __name__ == "__main__":
    raise SystemExit(main())
