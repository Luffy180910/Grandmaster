"""把 aramhex-data 的最新数据复制进安装包，并生成发布说明里的数据段落。

用法：python packaging/bundle_data.py <aramhex-data 仓库根目录> <输出目录> [--notes 输出.md]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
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
            f"安装包里打包了一份对局数据：{info}。没网也能直接用；能连上 GitHub 时程序会自动换成更新的数据。\n"
            "数据来源 github.com/czgreat/aramhex-data，协议 CC BY-NC 4.0，仅限非商业使用。\n",
            encoding="utf-8",
        )
    print(f"已打包 {len(files)} 个数据文件：{info}")
    print(f"TAG_SUFFIX=data{manifest.get('seq')}")
    print(f"DATA_PATCH={manifest.get('patch')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
