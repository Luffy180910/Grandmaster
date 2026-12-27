"""两个模式都用的说法：把数字写成给玩家看的话，搜索怎么比。各自的在 ``widgets/aram/wording.py`` 和 ``widgets/tft/wording.py``。"""

from __future__ import annotations

import re


def games_text(n: int) -> str:
    return f"{n / 10000:.1f} 万局" if n >= 10000 else f"{n} 局"


def search_key(text: str) -> str:
    """搜索时不管大小写和标点：输 kda 也能找到 K/DA。"""
    return re.sub(r"[\W_]", "", text).lower()
