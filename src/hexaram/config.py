"""用户设置与本地目录。"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

APP_DIR_NAME = "HexAram"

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
    auto_update_data: bool = True

    # 推荐引擎
    augment_prior_strength: float = 300.0
    champion_prior_strength: float = 2000.0
    swap_threshold_pp: float = 1.0

    # 识别
    ocr_backend: str = "auto"  # auto | windows | rapidocr | none
    ocr_language: str = "zh-Hans-CN"
    auto_scan: bool = True
    scan_interval_ms: int = 1200
    hotkey: str = "ctrl+alt+h"
    # 截屏区域（相对游戏窗口的比例）：left, top, right, bottom
    scan_region: list[float] = field(default_factory=lambda: [0.08, 0.12, 0.92, 0.72])

    # 客户端
    queue_ids: list[int] = field(default_factory=lambda: [2400])
    extra_lockfile_dirs: list[str] = field(default_factory=list)

    # 界面
    overlay_enabled: bool = True
    overlay_offset_y: int = 36

    # 个人
    nickname: str = "Luffy180910"
    motto: str = "期望值优先，方差随缘"
    avatar_path: str = ""  # 为空时显示六边形字母徽记
    accent: str = "#58C4DD"
    homepage: str = "https://luffy180910.github.io"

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
        return cls(**{k: v for k, v in raw.items() if k in known})

    def save(self, path: Path | None = None) -> None:
        path = path or self.path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
