"""用户设置与本地目录。"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from hexaram import MAYHEM_QUEUE_IDS

APP_DIR_NAME = "HexAram"

# 设置默认值的版本。默认值变化时，把旧默认值迁移成新的（用户自己改过的不动）。
PROFILE_VERSION = 5
_OLD_PROFILE_DEFAULTS = {
    1: {"nickname": "Luffy180910", "motto": "期望值优先，方差随缘"},
    2: {"auto_update_data": True},
    3: {"auto_update_data": False},  # 0.3.2 曾默认关闭联网更新，0.3.3 起恢复默认打开
    4: {"appearance": "dark"},  # 0.10 默认深色，0.11 起默认浅色
}

BANDS = {
    "all": "全体",
    "casual": "娱乐",
    "mid": "中分",
    "high": "前 5%",
}


def app_config_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return base / APP_DIR_NAME
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "hexaram"


def app_data_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return base / APP_DIR_NAME
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "hexaram"


@dataclass
class Settings:
    # 数据
    band: str = "all"
    data_dir: str = ""  # 为空时使用 app_data_dir()/data
    manifest_mirrors: list[str] = field(default_factory=list)  # 为空时使用内置镜像
    auto_update_data: bool = True  # 启动时先读安装包自带数据，再在后台联网检查并更新
    auto_update_app: bool = True  # 启动时检查程序新版本并在后台下载（增量包），退出时安装

    # 推荐引擎
    augment_prior_strength: float = 300.0
    champion_prior_strength: float = 2000.0
    swap_threshold_pp: float = 1.0

    # 识别
    ocr_backend: str = "auto"  # auto | windows | rapidocr | none
    ocr_language: str = "zh-Hans-CN"
    auto_scan: bool = True
    scan_interval_ms: int = 1200  # 拿不到游戏内数据时的识别间隔
    scan_debug: bool = True  # 保存识别不完整的截图（最多 40 张），排查用
    hotkey: str = "ctrl+alt+h"
    # 截屏区域（相对游戏窗口的比例）：left, top, right, bottom
    scan_region: list[float] = field(default_factory=lambda: [0.08, 0.12, 0.92, 0.72])

    # 客户端
    queue_ids: list[int] = field(default_factory=lambda: list(MAYHEM_QUEUE_IDS))
    extra_lockfile_dirs: list[str] = field(default_factory=list)

    # 界面
    overlay_enabled: bool = True  # 局内海克斯三选一提示
    overlay_offset_y: int = 36
    hud_champ_select: bool = True  # 选人时在客户端上显示胜率面板
    hud_champ_side: str = "right"  # right | left
    hud_build: str = "dead"  # 局内出装面板：dead（阵亡时显示）| always | off
    hud_build_hotkey: str = "ctrl+alt+b"

    # 个人
    nickname: str = "Luffy"
    motto: str = "lpl救世主-✌️神"
    avatar_path: str = ""  # 空：程序自带头像；"monogram"：六边形字母徽记；其他：图片路径
    accent: str = "#58C4DD"
    appearance: str = "light"  # 界面深浅：light / dark（游戏画面上的提示始终是深色）
    homepage: str = "https://luffy180910.github.io"
    fan_group: str = "1012710508"  # QQ 粉丝群
    profile_version: int = PROFILE_VERSION

    def resolved_data_dir(self) -> Path:
        return Path(self.data_dir) if self.data_dir else app_data_dir() / "data"

    @classmethod
    def path(cls) -> Path:
        return app_config_dir() / "settings.json"

    @classmethod
    def load(cls, path: Path | None = None) -> "Settings":
        path = path or cls.path()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        known = {f.name for f in fields(cls)}
        settings = cls(**{k: v for k, v in raw.items() if k in known})
        settings._migrate_profile(int(raw.get("profile_version", 1)))
        return settings

    def _migrate_profile(self, from_version: int) -> None:
        defaults = {f.name: f.default for f in fields(Settings)}
        for version in range(from_version, PROFILE_VERSION):
            for key, old in _OLD_PROFILE_DEFAULTS.get(version, {}).items():
                if getattr(self, key) == old:
                    setattr(self, key, defaults[key])
        self.profile_version = PROFILE_VERSION

    def save(self, path: Path | None = None) -> None:
        path = path or self.path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
