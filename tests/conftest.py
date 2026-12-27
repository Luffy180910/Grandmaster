"""测试夹具：一个很小的 aramhex-data 格式数据集。"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# 测试会连本机的假服务器。开着代理时不绕开的话，「连不上」会变成代理的回答，每次都有测试假失败
for _name in ("NO_PROXY", "no_proxy"):
    os.environ[_name] = ",".join(filter(None, [os.environ.get(_name), "127.0.0.1", "localhost"]))

# 英雄：1 强势（60%），2 弱势（45%），3 冷门小样本
HEROES = {
    "1": {"name": "强英雄", "title": "测试一号", "games": 100000, "wins": 60000},
    "2": {"name": "弱英雄", "title": "测试二号", "games": 100000, "wins": 45000},
    "3": {"name": "冷门", "title": "测试三号", "games": 2000, "wins": 1000},
}

AUGMENTS = {
    "101": {"name": "金色甲", "rarity": "gold"},
    "102": {"name": "金色乙", "rarity": "gold"},
    "103": {"name": "金色丙", "rarity": "gold"},
    "104": {"name": "金色丁", "rarity": "gold"},
    "105": {"name": "金色戊", "rarity": "gold"},
    "201": {"name": "棱彩之心", "rarity": "prismatic"},
    "301": {"name": "白银之刃", "rarity": "silver"},
    "401": {"name": "升级：中娅", "rarity": "prismatic"},
    "3081": {"name": "命运之武器", "rarity": "gold"},
    "999": {"name": "任务之王", "rarity": "gold"},
}


def rec(games: int, wins: int) -> dict:
    return {"games": games, "wins": wins, "win_rate": wins / games if games else 0, "low_sample": games < 3000}


HERO_AUGMENTS = {
    "1": {
        "101": rec(20000, 13000),  # 65%，比基线 60% 高
        "102": rec(20000, 11000),  # 55%
        "103": rec(20000, 12000),  # 60% = 基线
        "104": rec(3, 2),  # 只有 3 局：不在卡池
        "105": rec(8000, 4800),
        "3081": rec(5000, 3100),
        "401": rec(4000, 2600),
        "999": rec(5000, 2000),
    },
    "2": {
        "101": rec(20000, 10000),  # 50%，比基线 45% 高
        "102": rec(20000, 8000),  # 40%
        "103": rec(20000, 9000),  # 45%
        "104": rec(10000, 4500),
        "105": rec(8000, 3600),
    },
    "3": {"101": rec(100, 70)},
}

ITEMS = {
    "3157": {"name": "中娅沙漏", "category": "complete_equipment", "types": ["SpellDamage"], "total": 3250, "icon": ""},
    "3031": {"name": "无尽之刃", "category": "complete_equipment", "types": ["Damage"], "total": 3450, "icon": ""},
    "3089": {"name": "灭世者的死亡之帽", "category": "complete_equipment", "types": ["SpellDamage"], "total": 3600, "icon": ""},
    "1001": {"name": "鞋子", "category": "other", "types": ["Boots"], "total": 300, "icon": ""},
    "3036": {"name": "多米尼克领主的致意", "category": "complete_equipment", "types": ["Damage", "ArmorPenetration"], "total": 3300, "icon": ""},
    "3065": {"name": "振奋盔甲", "category": "complete_equipment", "types": ["Health", "SpellBlock"], "total": 2700, "icon": ""},
    "3075": {"name": "荆棘之甲", "category": "complete_equipment", "types": ["Health", "Armor"], "total": 2450, "icon": ""},
    "3999": {"name": "冷门装", "category": "complete_equipment", "types": ["Damage"], "total": 3000, "icon": ""},
    "3006": {"name": "狂战士胫甲", "category": "other", "types": ["Boots", "AttackSpeed"], "total": 1100, "icon": ""},
    "3111": {"name": "水银之靴", "category": "other", "types": ["Boots", "SpellBlock", "Tenacity"], "total": 1250, "icon": ""},
    "3047": {"name": "铁板靴", "category": "other", "types": ["Boots", "Armor"], "total": 1200, "icon": ""},
    # 中娅沙漏的配件
    "1058": {"name": "无用大棒", "category": "other", "types": ["SpellDamage"], "total": 1200, "into": ["3157", "3089"]},
    "1026": {"name": "爆裂魔杖", "category": "other", "types": ["SpellDamage"], "total": 850, "into": ["3157"]},
    "1052": {"name": "增幅典籍", "category": "other", "types": ["SpellDamage"], "total": 400, "into": ["1026"]},
}

# 成装持有：强英雄（1）出法强装，弱英雄（2）出物理装，冷门（3）出法强装
HERO_ITEMS = {
    "1": {
        "3157": rec(60000, 37000), "3089": rec(55000, 34000), "3031": rec(40000, 24800),
        "3036": rec(20000, 12800), "3065": rec(8000, 4880), "3075": rec(6000, 3500),
        "3999": rec(1000, 700),  # 只有 1% 的对局做过：不进候选
    },
    "2": {"3031": rec(70000, 32000), "3036": rec(30000, 14000)},
    "3": {"3157": rec(1500, 750)},
}
EQUIPMENT_TOTALS = {"1": rec(100000, 60000), "2": rec(100000, 45000), "3": rec(2000, 1000)}
HERO_ITEM_HOLDINGS = {
    "1": {"3006": rec(30000, 18000), "3111": rec(20000, 12400), "3047": rec(5000, 3000), "1001": rec(3000, 1700),
          "3157": rec(60000, 37000)},
}

CORE_BUILDS = {
    "1": [
        {"items": ["3157", "3089", "3031"], "ordered": True, "games": 3000, "wins": 1900, "win": 0.633, "pick": 0.1},
        {"items": ["3089", "3157", "3031"], "ordered": True, "games": 2000, "wins": 1200, "win": 0.6, "pick": 0.07},
    ]
}

HERO_AUGMENT_ITEMS = {
    "1": {
        "3081": {
            "baseline": {"games": 100000, "wins": 60000},
            "items": [
                {"item": "3031", "name": "无尽之刃", "games": 2000, "wins": 1300, "low_sample": False, "style": "不拆"},
            ],
            "note": "",
        }
    }
}

META = {
    "patch": "16.99",
    "mode": "normal",
    "label": "16.99 版本 · 常规",
    "snapshot_at": "2026-12-18T01:00:00+08:00",
    "matches": {"valid": 123456, "collected": 130000},
    "excluded_augments": {"999": "任务完成后替换成其他强化，结算持有有偏差"},
    "low_sample_threshold": 3000,
    "regions": ["测试区"],
}


def write_dataset(directory: Path, with_band: bool = True) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    files = {
        "meta.json": META,
        "heroes.json": HEROES,
        "augments.json": AUGMENTS,
        "hero_augments.json": HERO_AUGMENTS,
        "item_metadata.json": ITEMS,
        "core_builds.json": CORE_BUILDS,
        "hero_augment_items.json": HERO_AUGMENT_ITEMS,
        "hero_items.json": HERO_ITEMS,
        "equipment_recommendation_heroes.json": EQUIPMENT_TOTALS,
        "hero_item_holdings.json": HERO_ITEM_HOLDINGS,
        "equipment_heroes.json": EQUIPMENT_TOTALS,
    }
    if with_band:
        files["bands/high/heroes.json"] = {
            "1": {"name": "强英雄", "title": "测试一号", "games": 10000, "wins": 6200},
            "2": {"name": "弱英雄", "title": "测试二号", "games": 10000, "wins": 4400},
        }
        files["bands/high/hero_augments.json"] = {
            "1": {"101": rec(2000, 1400), "102": rec(2000, 1100), "103": rec(2000, 1200), "105": rec(10, 6)},
            "2": {"101": rec(2000, 1000), "102": rec(2000, 800), "103": rec(2000, 900)},
        }
        # 娱乐局：弱英雄的 102 在娱乐局明显更好（分段对比只会标出这一个）
        files["bands/casual/heroes.json"] = {
            "1": {"name": "强英雄", "title": "测试一号", "games": 20000, "wins": 12000},
            "2": {"name": "弱英雄", "title": "测试二号", "games": 20000, "wins": 8800},
        }
        files["bands/casual/hero_augments.json"] = {
            "1": {"101": rec(4000, 2600), "102": rec(4000, 2200), "103": rec(4000, 2400)},
            "2": {"101": rec(4000, 2000), "102": rec(4000, 2000), "103": rec(4000, 1800)},
        }
    for rel, content in files.items():
        path = directory / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
    return directory


@pytest.fixture()
def mini_dir(tmp_path: Path) -> Path:
    return write_dataset(tmp_path / "16.99-normal")


@pytest.fixture()
def mini_ds(mini_dir: Path):
    from grandmaster.data.aram import Dataset

    return Dataset.load(mini_dir)


@pytest.fixture()
def model(mini_ds):
    from grandmaster.engine.aram import AugmentModel

    return AugmentModel(mini_ds, strength=300, champion_strength=2000, pool_filter_min=3)


@pytest.fixture(scope="session")
def qapp():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


# ---------------------------------------------------------------------- 整个程序：设置、控制器、主窗口
@pytest.fixture()
def settings(tmp_path: Path, monkeypatch):
    """不联网、不识别屏幕；数据、战绩、对局记录、图标和令牌都放在临时文件夹，不碰本机真的那一份。

    不写设置文件，每存一次在 ``settings.saved`` 里记一份。要改别的项，就在测试文件里再写一个同名的夹具。
    """
    from grandmaster.config import Settings

    for name, folder in (("LOCALAPPDATA", "home"), ("XDG_DATA_HOME", "home"), ("APPDATA", "config"), ("XDG_CONFIG_HOME", "config")):
        monkeypatch.setenv(name, str(tmp_path / folder))  # Windows 和别的系统各看各的
    s = Settings(data_dir=str(tmp_path / "data"), auto_update_data=False, auto_update_app=False, ocr_backend="none")
    s.saved = []
    s.save = lambda *a, **k: s.saved.append(asdict(s))
    return s


@pytest.fixture()
def controller(qapp, settings):
    """还没有 ``start``：不读客户端，数据要自己 ``c.data.load(mini_dir)``。"""
    from PySide6.QtCore import QCoreApplication, QEvent, QObject

    from grandmaster.services.controller import Controller

    c = Controller(settings)
    yield c
    c.shutdown()
    for receiver in (c, *c.findChildren(QObject)):  # 后台刚算完的结果不送了，不然会送到下一个测试里。别的不能丢，Qt 自己也靠它启动动画
        QCoreApplication.removePostedEvents(receiver, QEvent.Type.MetaCall.value)


@pytest.fixture()
def window(controller):
    """主窗口，还没有显示出来。控制器是 ``window.c``。"""
    from grandmaster.ui.window import MainWindow

    w = MainWindow(controller)
    yield w
    w.close()


@pytest.fixture()
def ingame(window):
    """叠在客户端和游戏上的那一层，已经接到主窗口上。``ingame.found`` 是「找到」的窗口，按类名放。"""
    from grandmaster.ui.ingame.layer import InGameLayer

    found: dict = {}
    layer = InGameLayer(window.c, window.theme, window_finder=found.get)
    layer.found = found
    window.attach(layer)
    yield layer
    layer.close()


@pytest.fixture(autouse=True)
def _wait_for_the_background(monkeypatch):
    """收尾时等后台线程做完再放手。

    后台正做着的事还拿着界面对象。测试先结束的话，那个对象会在后台线程里被删掉，界面线程正好在处理它的信号时，
    整个测试进程就崩了（2026-12-24 在 Windows 上碰到过）。软件里这些对象一直用到退出，没有这个问题。
    """
    from grandmaster.services.workers import Workers

    stop = Workers.shutdown

    def stop_and_wait(self: Workers) -> None:
        stop(self)
        for pool in self.pools:
            pool.shutdown(wait=True)

    monkeypatch.setattr(Workers, "shutdown", stop_and_wait)


@pytest.fixture(autouse=True)
def _no_icon_download(monkeypatch):
    """界面测试不下载图标：没有图标时显示文字，正好也检查了这条退路。"""
    try:
        from grandmaster.ui.icons import IconCache
    except ImportError:  # 没装 PySide6
        return
    monkeypatch.setattr(IconCache, "_request", lambda self, url: None)
