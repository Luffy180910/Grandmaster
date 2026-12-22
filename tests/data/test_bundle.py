"""打包脚本：把数据和图标放进安装包。"""

import json
import subprocess
import sys
from pathlib import Path

from hexaram.data import Dataset
from hexaram.data.bundled import bundled_data_root, bundled_seq
from tests.helpers import make_repo

ROOT = Path(__file__).resolve().parents[2]


def test_bundle_data_script(tmp_path, monkeypatch):
    repo, manifest, _ = make_repo(tmp_path, seq=12)
    (repo / "LICENSE").write_text("CC BY-NC 4.0", encoding="utf-8")
    # 装备图标：用本地 file:// 地址代替网络
    icon = tmp_path / "3157.png"
    icon.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 32)
    meta_path = repo / manifest["path"] / "item_metadata.json"
    items = json.loads(meta_path.read_text(encoding="utf-8"))
    items["3157"]["icon"] = icon.as_uri()
    items["3031"]["icon"] = (tmp_path / "missing.png").as_uri()
    meta_path.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    # 英雄头像和海克斯图标：用本地目录代替 CommunityDragon
    from PIL import Image

    cdragon = tmp_path / "cdragon"
    (cdragon / "v1" / "champion-icons").mkdir(parents=True)
    Image.new("RGBA", (300, 300), (200, 80, 40, 255)).save(cdragon / "v1" / "champion-icons" / "1.png")
    (cdragon / "assets").mkdir()
    Image.new("RGBA", (256, 256), (255, 255, 255, 90)).save(cdragon / "assets" / "a_large.png")
    Image.new("RGBA", (48, 48), (255, 255, 255, 90)).save(cdragon / "assets" / "b_small.png")
    (cdragon / "v1" / "cherry-augments.json").write_text(json.dumps([
        {"id": 101, "augmentSmallIconPath": "/lol-game-data/assets/ASSETS/A_small.png"},  # 有大图，用大图
        {"id": 102, "augmentSmallIconPath": "/lol-game-data/assets/ASSETS/B_small.png"},  # 只有小图
        {"id": 424242, "augmentSmallIconPath": "/lol-game-data/assets/ASSETS/A_small.png"},  # 不在数据里
    ]), encoding="utf-8")
    # 改了文件要同步清单里的 SHA-256
    import hashlib
    latest = json.loads((repo / "latest.json").read_text(encoding="utf-8"))
    latest["files"]["item_metadata.json"]["sha256"] = hashlib.sha256(meta_path.read_bytes()).hexdigest()
    (repo / "latest.json").write_text(json.dumps(latest), encoding="utf-8")
    dest = tmp_path / "out" / "data"
    notes = tmp_path / "notes.md"
    out = subprocess.run(
        [sys.executable, str(ROOT / "packaging" / "bundle_data.py"), str(repo), str(dest), "--notes", str(notes), "--icons"],
        capture_output=True, text=True, encoding="utf-8", check=True,
        env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8", "HEXARAM_CDRAGON": cdragon.as_uri() + "/"},
    ).stdout
    assert "TAG_SUFFIX=data12" in out
    assert "装备图标：1/" in out and "英雄头像：1/" in out and "海克斯图标：2/" in out  # 缺失的被跳过
    assert len(list((dest / "icons").glob("*.png"))) == 4
    mapping = json.loads((dest / "icons" / "augment_icons.json").read_text(encoding="utf-8"))
    assert mapping["101"].endswith("/assets/a_large.png") and mapping["102"].endswith("/assets/b_small.png")
    from hexaram.data.icon_urls import icon_file_name
    portrait = (dest / "icons" / icon_file_name(cdragon.as_uri() + "/v1/champion-icons/1.png")).read_bytes()
    assert portrait[:3] == b"\xff\xd8\xff" and len(portrait) < 5000  # 缩小并转成 JPEG
    assert (dest / "LICENSE").exists() and (dest / "数据说明.txt").exists()
    assert "CC BY-NC 4.0" in notes.read_text(encoding="utf-8")
    monkeypatch.setenv("HEXARAM_BUNDLED_DATA", str(dest))
    assert bundled_data_root() == dest
    assert bundled_seq(dest) == 12
    manifest = json.loads((dest / "latest.json").read_text(encoding="utf-8"))
    ds = Dataset.load(dest / manifest["path"], band="high")
    assert ds.band == "high" and ds.champion_by_name("强英雄")
    assert ds.meta.seq == 12  # 数据目录里的 manifest.json
    from hexaram.data.bundled import bundled_dataset_dir, bundled_icons_dir
    assert bundled_dataset_dir(dest) == dest / manifest["path"]
    assert bundled_icons_dir() == dest / "icons"
