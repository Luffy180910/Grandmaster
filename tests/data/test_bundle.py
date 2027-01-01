"""打包脚本：把数据和图标放进安装包。"""

import gzip
import io
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from grandmaster.data.aram import Dataset
from grandmaster.data.bundled import bundled_data_root, bundled_manifest
from tests.data.tft import raw, stats_raw
from tests.helpers import FakeHttp, make_repo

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
    # 海克斯说明：游戏文件放在镜像的 game/ 里
    from grandmaster.data.aram.augment_texts import MODE_FILE, STRINGS_FILE

    augment = {"__type": "AugmentData", "AugmentPlatformId": 101, "RootSpell": "S", "DescriptionTra": "Card", "AugmentTooltipTra": "Card"}
    for path, content in ((MODE_FILE, {"A": augment, "S": {"mSpell": {}}}), (STRINGS_FILE, {"entries": {"card": "获得<b>护盾</b>。"}})):
        (cdragon / "game" / path).parent.mkdir(parents=True)
        (cdragon / "game" / path).write_text(json.dumps(content), encoding="utf-8")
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
        env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8", "GRANDMASTER_CDRAGON": cdragon.as_uri() + "/"},
    ).stdout
    assert "TAG_SUFFIX=data12" in out
    assert "装备图标：1/" in out and "英雄头像：1/" in out and "海克斯图标：2/" in out  # 缺失的被跳过
    assert "海克斯说明：1/" in out and "::warning::这些海克斯的说明拼不出来" in out
    assert len(list((dest / "icons").glob("*.png"))) == 4
    mapping = json.loads((dest / "icons" / "augment_icons.json").read_text(encoding="utf-8"))
    assert mapping["101"].endswith("/assets/a_large.png") and mapping["102"].endswith("/assets/b_small.png")
    from grandmaster.data.icon_urls import icon_file_name
    portrait = (dest / "icons" / icon_file_name(cdragon.as_uri() + "/v1/champion-icons/1.png")).read_bytes()
    assert portrait[:3] == b"\xff\xd8\xff" and len(portrait) < 5000  # 缩小并转成 JPEG
    assert (dest / "LICENSE").exists() and (dest / "DATA.txt").exists()
    assert all(p.name.isascii() for p in dest.rglob("*"))  # 中文名的文件一变，增量包就生成不出来
    assert "CC BY-NC 4.0" in notes.read_text(encoding="utf-8")
    monkeypatch.setenv("GRANDMASTER_BUNDLED_DATA", str(dest))
    assert bundled_data_root() == dest
    assert bundled_manifest(dest)["seq"] == 12
    manifest = json.loads((dest / "latest.json").read_text(encoding="utf-8"))
    ds = Dataset.load(dest / manifest["path"], band="high")
    assert ds.band == "high" and ds.champion_by_name("强英雄")
    assert ds.meta.seq == 12  # 数据目录里的 manifest.json
    from grandmaster.data.bundled import bundled_augment_texts, bundled_dataset_dir, bundled_icons_dir, bundled_tft_dir
    words = bundled_augment_texts()
    assert words == {"patch": manifest["patch"], "texts": {"101": "获得护盾。"}}
    assert bundled_dataset_dir(dest) == dest / manifest["path"]
    assert bundled_icons_dir() == dest / "icons" and bundled_tft_dir() is None

    # 有上一版安装包时：游戏版本没变就不再下载图标，变了才重新下载；站点连不上时用上一版的
    face = icon_file_name(cdragon.as_uri() + "/v1/champion-icons/1.png")

    def again(name):
        target = tmp_path / name / "data"
        out = subprocess.run(
            [sys.executable, str(ROOT / "packaging" / "bundle_data.py"), str(repo), str(target), "--icons", "--previous", str(dest)],
            capture_output=True, text=True, encoding="utf-8", check=True,
            env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8", "GRANDMASTER_CDRAGON": cdragon.as_uri() + "/"},
        ).stdout
        assert "装备图标：1/" in out and "英雄头像：1/" in out and "海克斯图标：2/" in out
        assert json.loads((target / "icons" / "augment_icons.json").read_text(encoding="utf-8")) == mapping
        assert json.loads((target / "augment_texts.json").read_text(encoding="utf-8")) == words
        return (target / "icons" / face).read_bytes()

    Image.new("RGBA", (300, 300), (20, 60, 220, 255)).save(cdragon / "v1" / "champion-icons" / "1.png")
    assert again("same") == portrait
    (dest / "latest.json").write_text(json.dumps({**manifest, "patch": "1.1"}), encoding="utf-8")
    assert again("newer") != portrait
    shutil.rmtree(cdragon)
    icon.unlink()
    assert again("offline") == portrait


def test_no_augment_texts_from_another_patch(tmp_path, monkeypatch, capsys):
    monkeypatch.syspath_prepend(str(ROOT / "packaging"))
    import bundle_data

    (tmp_path / "augments.json").write_text(json.dumps({"101": {"name": "升级"}}), encoding="utf-8")
    (tmp_path / "augment_texts.json").write_text(json.dumps({"patch": "16.98", "texts": {"101": "旧的"}}), encoding="utf-8")
    dest = tmp_path / "dest"
    dest.mkdir()
    for answer in (None, b"<html>busy</html>"):
        monkeypatch.setattr(bundle_data, "fetch", lambda url, answer=answer: answer)
        bundle_data.bundle_texts(tmp_path / "augments.json", dest, "16.99", tmp_path)
        assert not (dest / "augment_texts.json").exists() and "不带海克斯说明" in capsys.readouterr().out


def test_fetch_unzips_and_retries_a_broken_download(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "packaging"))
    from http.client import IncompleteRead

    import bundle_data

    class Resp(io.BytesIO):
        headers = {"Content-Encoding": "gzip"}

        def read(self):
            broken.append(1)
            if len(broken) == 1:
                raise IncompleteRead(b"")
            return super().read()

    broken = []
    monkeypatch.setattr(bundle_data.time, "sleep", lambda s: None)
    monkeypatch.setattr(bundle_data.urllib.request, "urlopen", lambda req, timeout: Resp(gzip.compress(b"text")))
    assert bundle_data.fetch("https://x.example/a.json") == b"text"


# ---------------------------------------------------------------------- 云顶
def png(size, alpha=False):
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGBA", (size, size), (200, 80, 40, 90 if alpha else 255)).save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def pack(tmp_path, monkeypatch):
    """运行云顶的打包脚本：不联网，不等待。返回退出码，下载过的图标记在 pack.icons 里。"""
    pytest.importorskip("PIL")
    monkeypatch.syspath_prepend(str(ROOT / "packaging"))
    import bundle_data
    import bundle_tft

    site = tmp_path / "tftstats-site"
    (site / "data").mkdir(parents=True)
    for url, data in stats_raw.serve().items():
        (site / "data" / url.rsplit("/", 1)[1]).write_bytes(data)
    monkeypatch.setattr(bundle_tft, "WAITS", (0, 0))

    def run(dest, *args, online=True):
        def fetch(url, tries=3):
            run.icons.append(url)
            return png(200, alpha="equip" in url) if online else None

        run.icons.clear()
        monkeypatch.setattr(bundle_data, "fetch", fetch)
        return bundle_tft.main([str(dest), *map(str, args)], FakeHttp(raw.serve() if online else {}))

    run.site, run.icons = site, []
    return run


def names(folder):
    return {p.name for p in folder.iterdir()}


def test_bundle_tft_then_open_offline(tmp_path, pack, monkeypatch):
    from grandmaster.data.bundled import bundled_tft_dir
    from grandmaster.data.icon_urls import icon_file_name
    from grandmaster.data.tft.local import load_local

    dest, notes = tmp_path / "data", tmp_path / "notes.md"
    dest.mkdir()
    (dest / "latest.json").write_text("{}", encoding="utf-8")
    assert pack(dest, "--tftstats", pack.site, "--notes", notes) == 0
    monkeypatch.setenv("GRANDMASTER_BUNDLED_DATA", str(dest))
    catalog, stats = load_local([bundled_tft_dir(), tmp_path / "没有缓存"])
    assert catalog.set_no == 19 and [s.games for s in stats.values()] == [28153, 14725, 20000]
    icons = {r.icon for rows in (catalog.units, catalog.items, catalog.augments, catalog.traits) for r in rows.values() if r.icon}
    assert names(dest / "icons") == {icon_file_name(url) for url in icons} and icons
    assert all(p.name.isascii() for p in dest.rglob("*"))
    for text in (notes.read_text(encoding="utf-8"), (dest / "DATA.txt").read_text(encoding="utf-8")):
        assert "S19" in text and "tftstats" in text and "作者同意" in text and "王者 20,000 局" in text


def test_bundle_tft_without_stats(tmp_path, pack, capsys):
    from grandmaster.data.tft.local import load_local

    data = tmp_path / "data"
    assert pack(data) == 0 and "tftstats" not in (data / "DATA.txt").read_text(encoding="utf-8")
    # 国服先换了赛季，或者作者的仓库没拿到：只带资料，不能让整个打包失败
    for site in (tmp_path / "没有", pack.site):
        if site.exists():
            meta = stats_raw.meta()
            meta["patches"], meta["combos"] = ["18.9"], [{"id": "18.9_master_all", "boards": 90000, "games": 11250}]
            (site / "data" / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
        assert pack(data, "--tftstats", site) == 0
        catalog, stats = load_local([data / "tft"])
        assert catalog.units and stats == {} and "::warning::" in capsys.readouterr().out


def test_bundle_tft_reuses_the_previous_package(tmp_path, pack):
    from grandmaster.data.tft.local import load_local

    old, new, offline = tmp_path / "old", tmp_path / "new", tmp_path / "offline"
    pack(old, "--tftstats", pack.site)
    assert pack.icons
    # 版本没变：图标原样拿过来，文件一个字节都不变，增量包里就没有它们
    pack(new, "--tftstats", pack.site, "--previous", old)
    assert pack.icons == [] and names(new / "icons") == names(old / "icons")
    # 0.16 放的是另一套小图标，那时还没有 DATA.txt：重新下载
    (old / "DATA.txt").unlink()
    pack(tmp_path / "from_016", "--previous", old)
    assert len(pack.icons) == len(names(old / "icons"))
    # 什么都连不上：全用上一版的，不影响大乱斗发新数据
    assert pack(offline, "--tftstats", tmp_path / "没有", "--previous", old, online=False) == 0
    assert load_local([offline / "tft"]) == load_local([old / "tft"]) and names(offline / "icons") == names(old / "icons")
    with pytest.raises(SystemExit, match="没有云顶资料"):  # 连上一版都没有：不打包，免得更新后反而没了
        pack(tmp_path / "none", online=False)


def test_give_up_when_icon_site_is_down(tmp_path, pack, monkeypatch):
    """站点连不上时不一张张等到超时；中间断几张不算。"""
    import bundle_data

    calls = []
    jobs = {str(i): [f"https://x.example/{i}.png"] for i in range(200)}
    monkeypatch.setattr(bundle_data, "fetch", lambda url: calls.append(url))
    assert bundle_data.save_all(jobs, tmp_path) == {} and len(calls) < 60
    calls.clear()
    monkeypatch.setattr(bundle_data, "fetch", lambda url: calls.append(url) or (png(8) if len(calls) % 3 else None))
    assert len(bundle_data.save_all(jobs, tmp_path)) > 120 and len(calls) == 200


def test_local_tft_prefers_the_newer_copy(tmp_path):
    from grandmaster.data.tft.local import load_local
    from grandmaster.data.tft.stats_source import updated

    old, new = tmp_path / "bundled", tmp_path / "cache"
    stats_raw.write_tft(old, updated="2026-12-20 08:00 UTC")
    stats_raw.write_tft(new, updated="2026-12-22 08:00 UTC")
    for order in ([old, new], [new, old], [None, old, new]):
        assert updated(load_local(order)[1]).startswith("2026-12-22")
    newer = {n: t.replace("16.24", "16.25") for n, t in raw.files().items()}
    stats_raw.write_tft(old, newer, updated="2026-12-20 08:00 UTC")  # 资料这边更新，统计那边更新：各用各的新的
    catalog, stats = load_local([old, new])
    assert catalog.patch == "16.25" and updated(stats).startswith("2026-12-22")
    for name in ("stats", "units"):  # 0.15 的缓存只有大师以上一份，文件名也不同：当作没有
        (new / "stats" / f"{name}_master.json").rename(new / "stats" / f"{name}.json")
        for rank in ("gm", "chal"):
            (new / "stats" / f"{name}_{rank}.json").unlink()
    (new / "current.txt").write_text("../../etc", encoding="utf-8")  # 损坏的不用
    assert updated(load_local([old, new])[1]).startswith("2026-12-20")
    assert updated(load_local([old])[1]).startswith("2026-12-20")
    assert load_local([tmp_path / "空", None]) == (None, {})
