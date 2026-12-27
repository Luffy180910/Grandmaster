"""图标地址和文件名规则，还有游戏文件的地址。程序和打包脚本共用，不依赖 Qt。

英雄头像、海克斯图标和说明来自 CommunityDragon（官方客户端和游戏文件的公开镜像），归 Riot Games 所有：
只在打包时下载进安装包，不提交到仓库。
"""

from __future__ import annotations

import hashlib
import os

SITE = "https://raw.communitydragon.org/"
MIRROR = os.environ.get("GRANDMASTER_CDRAGON")  # 可以换成镜像地址（测试里换成本地目录）
CDRAGON = MIRROR or SITE + "latest/plugins/rcp-be-lol-game-data/global/default/"
AUGMENT_LIST = CDRAGON + "v1/cherry-augments.json"
AUGMENT_MAP = "augment_icons.json"  # 打包时生成：海克斯编号 → 图标地址


def game_file_url(path: str, patch: str) -> str:
    """游戏文件的地址。按版本号取，和统计数据是同一个版本；用镜像时放在它的 game/ 里。"""
    return f"{MIRROR or f'{SITE}{patch}/'}game/{path}"


def champion_icon_url(champion_id: int) -> str:
    return f"{CDRAGON}v1/champion-icons/{int(champion_id)}.png"


def asset_url(path: str) -> str:
    """客户端资源路径（/lol-game-data/assets/...）→ CommunityDragon 地址，后者全部小写。"""
    prefix = "/lol-game-data/assets/"
    return CDRAGON + path[len(prefix):].lower() if path.lower().startswith(prefix) else ""


def icon_file_name(url: str) -> str:
    """缓存文件名。扩展名固定是 .png，实际内容可能是 JPEG，读取时按内容识别。"""
    return hashlib.sha1(url.encode("utf-8")).hexdigest() + ".png"
