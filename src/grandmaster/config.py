"""用户设置与本地目录。"""

from __future__ import annotations

import json
import os
import shutil
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

# 存东西的文件夹。本地数据不能叫 Grandmaster：%LOCALAPPDATA%\Grandmaster 是安装目录，卸载时整个删掉
CONFIG_DIR_NAME = "Grandmaster"  # %APPDATA% 下：设置
DATA_DIR_NAME = "GrandmasterData"  # %LOCALAPPDATA% 下：数据、图标、战绩和对局记录
_OTHER_DIR_NAME = "grandmaster"  # 不是 Windows 的时候（开发用）
# 改名前的文件夹。第一次用新名字时整个搬过来（见 _moved_here），设置、战绩和对局记录都在里面
OLD_DIR_NAME = "HexAram"
_OLD_OTHER_DIR_NAME = "hexaram"

# 设置默认值的版本。默认值变化时，把旧默认值迁移成新的（用户自己改过的不动）。
PROFILE_VERSION = 9
_OLD_PROFILE_DEFAULTS = {
    1: {"nickname": "Luffy180910", "motto": "期望值优先，方差随缘"},
    2: {"auto_update_data": True},
    3: {"auto_update_data": False},  # 0.3.2 曾默认关闭联网更新，0.3.3 起恢复默认打开
    4: {"appearance": "dark"},  # 0.10 默认深色，0.11 起默认浅色
    5: {"chat_key": "~"},  # 试用版原来按住 ~，游戏里它是「仅攻击英雄」，改成游戏没用到的键
    6: {"accent": "#58C4DD"},  # 换成 Paper Terminal 的样子以后，默认的强调色是墨蓝
    7: {"auto_accept": False, "lookup_players": False, "quick_chat": False, "tft_record": False},
    8: {"homepage": "https://luffy180910.github.io"},  # 域名换成 luffy-d.me，直接指向 Grandmaster 下载页
}

# 快捷发话自带的短语。国服有屏蔽词，会拦下来甚至禁言，所以只写平常打配合的话
CHAT_LINES = (
    "等一下，人齐了再开",
    "我有大招，可以开",
    "我大招没好，先别开",
    "先退，守塔",
    "先推塔，别追",
    "先打前排",
    "先打后排",
    "打得好",
    "谢谢",
)

# 对局里发给所有人（自动加 /all）的互动短语，保持友好，避开国服屏蔽词
CHAT_ALL_LINES = (
    "对面打得好",
    "这波算你帅",
    "兄弟别追了",
    "放我一马，刚复活",
    "好操作",
    "来中路碰一碰",
    "打得好，下局见",
)

# 两个模式：程序里用的代号、显示的名字，和客户端里的编号
ARAM, TFT = "aram", "tft"
MODE_NAMES = {ARAM: "大乱斗", TFT: "云顶"}
MAYHEM_QUEUE_IDS = (2400,)
MAYHEM_GAME_MODE = "KIWI"
# 云顶的匹配、排位、狂暴模式、双人作战。这是外服的编号，国服还没在真实客户端上核对过：
# 用 `grandmaster lcu` 能看到当前队列编号和判断结果，不一样时改设置文件里的 tft_queue_ids
TFT_QUEUE_IDS = (1090, 1100, 1130, 1160)

BANDS = {
    "all": "全体",
    "casual": "娱乐",
    "mid": "中分",
    "high": "前 5%",
}


def app_config_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return _moved_here(base / OLD_DIR_NAME, base / CONFIG_DIR_NAME)
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return _moved_here(base / _OLD_OTHER_DIR_NAME, base / _OTHER_DIR_NAME)


def app_data_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return _moved_here(base / OLD_DIR_NAME, base / DATA_DIR_NAME)
    base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return _moved_here(base / _OLD_OTHER_DIR_NAME, base / _OTHER_DIR_NAME)


def own_dirs() -> list[Path]:
    """软件自己建的文件夹，卸载时玩家选了一起删才用。玩家自己指定的数据目录（``data_dir``）不算。

    改名前的也算上：当时没搬成、只复制了一份的话它还在，留着的话重新安装时又会搬回来。
    """
    old = OLD_DIR_NAME if sys.platform == "win32" else _OLD_OTHER_DIR_NAME
    return [d for new in (app_config_dir(), app_data_dir()) for d in (new, new.with_name(old))]


def _moved_here(old: Path, new: Path) -> Path:
    """新文件夹还没有、旧文件夹在：把旧的整个搬过来。返回新文件夹。

    先直接改名，一步完成，不会搬到一半。改不了名（例如旧版软件还开着、占着文件）就复制一份，旧的留着不动，
    复制先放在临时文件夹里，完整了才换成正式的名字，所以不会留下搬了一半的新文件夹。
    """
    if new.exists() or not old.is_dir():
        return new
    try:
        old.rename(new)
        return new
    except OSError:
        pass
    temp = new.with_name(new.name + ".moving")
    try:
        shutil.rmtree(temp, ignore_errors=True)
        shutil.copytree(old, temp)
        temp.rename(new)
    except OSError:
        shutil.rmtree(temp, ignore_errors=True)  # 没搬成：旧文件夹不动，这次先用新的空文件夹
    return new


@dataclass
class Settings:
    # 数据
    band: str = "all"
    data_dir: str = ""  # 为空时使用 app_data_dir()/data
    manifest_mirrors: list[str] = field(default_factory=list)  # 为空时使用内置镜像
    auto_update_app: bool = True  # 每天检查一次新版本并在后台下载（增量包，带着新数据），退出时安装
    auto_update_data: bool = True  # 数据一周没更新、又没有新版本时，单独联网查一次
    trial_builds: bool = False  # 提前收到还没正式发布的试用版。给作者用的，开关平时不显示，要自己打开

    # 推荐引擎
    augment_prior_strength: float = 300.0
    champion_prior_strength: float = 2000.0
    swap_threshold_pp: float = 1.0

    # 识别
    ocr_backend: str = "auto"  # auto | windows | rapidocr | none
    ocr_language: str = "zh-Hans-CN"
    auto_scan: bool = True
    scan_debug: bool = True  # 有卡没认出来时存一张截图（最多 40 张，只在本机），排查用
    hotkey: str = "ctrl+alt+h"
    # 标准位置上没有卡时，在这块区域里找卡框（相对游戏窗口的比例）：left, top, right, bottom
    scan_region: list[float] = field(default_factory=lambda: [0.08, 0.12, 0.92, 0.72])

    # 客户端
    queue_ids: list[int] = field(default_factory=lambda: list(MAYHEM_QUEUE_IDS))
    tft_queue_ids: list[int] = field(default_factory=lambda: list(TFT_QUEUE_IDS))
    extra_lockfile_dirs: list[str] = field(default_factory=list)
    auto_accept: bool = True  # 找到对局后直接接受
    lookup_players: bool = True  # 查这一局的队友和对手最近的战绩
    quick_chat: bool = True  # 按住一个键挑一句，松开替玩家打进聊天框
    chat_key: str = "f6"  # 按住哪个键。按的时候游戏也收得到，要选游戏里没用到的
    chat_lines: list[str] = field(default_factory=lambda: list(CHAT_LINES))  # 最多九句
    chat_all_enabled: bool = True  # 对局里同时显示「发给所有人」一栏，自动加 /all 和对面互动
    chat_all_lines: list[str] = field(default_factory=lambda: list(CHAT_ALL_LINES))  # 最多九句
    run_as_admin: bool = False  # 打开程序时换成管理员身份（Windows 每次都会问），快捷发话要用

    # 出错记录
    error_reports: bool = True  # 程序发现自己出错时截图存一份，只在本机（最多 30 份）
    feedback_hotkey: str = "ctrl+alt+j"  # 程序看不出来的问题，在游戏或客户端里按这个也存一份。J 在游戏里没有用处

    # 云顶
    mode: str = "aram"  # 打开时显示哪个模式：aram | tft
    tft_rank: str = "master"  # 云顶统计看哪个段位：master | gm | chal
    follow_client: bool = True  # 客户端进了另一个模式的房间时，程序跟着切过去
    tft_record: bool = True  # 记录自己的云顶对局：局中读选海克斯的界面和回合数据，平时读自己的战绩
    tft_capture_battles: bool = False  # 自动采集每个回合的开打与结束画面（仅存本机，供后续校准模拟引擎用）
    tft_double_two_star_alert: bool = True  # 发现对手持有两个两星同弈子时局内强提醒（追三预警）
    tft_pos_overlay: bool = True  # 点击站位优化后自动在屏幕上投影/悬浮显示更优站位
    # 桌宠与截图
    tft_pet: bool = True  # 对局里有个桌宠走来走去，说几句刚发生的事。它看的是记录读到的数字，要先打开 tft_record
    aram_pet: bool = True  # 大乱斗对局里也放出路飞小人，平时半透明，按住菜单键用快捷功能
    tft_pet_place: str = "free"  # 桌宠走哪里：free 自由走 | shop 沿着商店上沿 | corners 只在两个下角
    tft_pet_talk: str = "normal"  # 桌宠话多少：quiet | normal | chatty
    tft_pet_voice: bool = True  # 路飞离线中文语音播报云顶高手提醒
    tft_pet_voice_level: str = "key"  # 语音播报范围：urgent 仅紧急 | key 关键提醒 | all 全部
    tft_pet_voice_rate: int = 1  # 语音语速：-1 偏慢 | 0 正常 | 1 偏快 | 2 快速
    tft_pet_voice_volume: int = 85  # 语音音量 0~100
    pet_key: str = "f7"  # 按住呼出路飞功能菜单的键，松开触发滑选到的按钮
    screenshot_dir: str = ""  # 局内截图存放目录，为空时使用 app_data_dir()/screenshots

    # 界面
    overlay_enabled: bool = True  # 局内海克斯三选一提示
    overlay_offset_y: int = 36
    hud_champ_select: bool = True  # 选人时在客户端旁边显示胜率面板
    hud_champ_side: str = "right"  # right | left
    hud_loading: bool = True  # 加载界面两边显示队友和对手的战绩，要先打开 lookup_players
    hud_post_game: bool = True  # 打完在客户端旁边显示赛后小结：谁 C、谁坑
    hud_build: str = "dead"  # 局内出装面板：dead（开局和阵亡时显示）| always | off
    hud_build_hotkey: str = "ctrl+alt+b"
    close_to_tray: bool = True  # 点关闭按钮时放进系统托盘（隐藏栏），右键点「退出」才彻底关闭

    # 个人
    nickname: str = "Luffy"
    motto: str = "lpl救世主-✌️神"
    avatar_path: str = ""  # 空：程序自带头像；"monogram"：昵称的第一个字；其他：图片路径
    accent: str = "#7198CA"
    appearance: str = "light"  # 界面深浅：light / dark（游戏画面上的提示始终是深色）
    homepage: str = "https://luffy-d.me/projects/hex-aram-assistant/"
    fan_group: str = "1012710508"  # QQ 粉丝群
    profile_version: int = PROFILE_VERSION

    def resolved_data_dir(self) -> Path:
        return Path(self.data_dir) if self.data_dir else app_data_dir() / "data"

    def resolved_screenshot_dir(self) -> Path:
        return Path(self.screenshot_dir) if self.screenshot_dir else app_data_dir() / "screenshots"

    def resolved_battle_capture_dir(self) -> Path:
        return app_data_dir() / "tft-battles"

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
