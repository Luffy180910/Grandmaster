"""国服云顶的独立客户端。

云顶从 18.6（2026-11）起不再从英雄联盟客户端启动，国服也一样，所以：

- 英雄联盟客户端的接口里看不到云顶的房间和对局；
- 游戏内的 127.0.0.1:2999 接口没有了；
- 独立客户端自己带着一份 LCU 接口，端口和令牌写在 ``TFTTencentClient.exe`` 的启动参数里。

真正画游戏的是 ``TFTTencentClient-Win64-Shipping.exe``，受反作弊保护，只看名字，不要去打开它。
"""

from __future__ import annotations

import re

from grandmaster.game.lcu.credentials import LcuCredentials

LAUNCHER_EXE = "TFTTencentClient.exe"
GAME_EXE = "TFTTencentClient-Win64-Shipping.exe"

_PORT = re.compile(r'\bLeagueClientPort\s*=\s*"?(\d{1,5})(?=["\s]|$)', re.IGNORECASE)
_TOKEN = re.compile(r'\bLeagueClientAuthToken\s*=\s*"?([\w-]{1,256})(?=["\s]|$)', re.IGNORECASE | re.ASCII)


def parse_command_line(text: str | None) -> LcuCredentials | None:
    port, token = _PORT.search(text or ""), _TOKEN.search(text or "")
    if not port or not token or not 0 < int(port[1]) < 65536:
        return None
    return LcuCredentials(int(port[1]), token[1], source="tft")
