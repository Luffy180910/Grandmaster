"""服务层对外给出的状态：客户端快照、一次三选一。"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from grandmaster import MAYHEM_GAME_MODE
from grandmaster.engine.aram import SelectionAdvice
from grandmaster.game.lcu import ChampSelectState, Seat
from grandmaster.game.live import LiveState
from grandmaster.game.mode import MODE_LABELS, TFT, detect_mode
from grandmaster.geometry import Rect
from grandmaster.vision.matcher import DetectedCard

IN_GAME_PHASES = {"GameStart", "InProgress", "Reconnect"}
READY_CHECK = "ReadyCheck"  # 找到对局，等大家确认
# 进游戏之前的阶段。云顶没有选人阶段，要在这里读队列编号，才能提前知道是哪个模式
PRE_GAME_PHASES = {"Lobby", "Matchmaking", READY_CHECK}
POST_GAME_PHASES = {"WaitingForStats", "PreEndOfGame", "EndOfGame", "Lobby", "None", None}
PHASE_LABELS = {
    "Lobby": "在房间里", "Matchmaking": "排队中", READY_CHECK: "确认对局", "ChampSelect": "选人中",
    "GameStart": "进入游戏", "InProgress": "游戏中", "Reconnect": "重新连接", "WaitingForStats": "结算中",
    "PreEndOfGame": "结算中", "EndOfGame": "对局结束", "None": "空闲",
}


@dataclass
class ClientSnapshot:
    """某一刻客户端和游戏的状态。"""

    lcu_connected: bool = False
    lcu_message: str = "未连接客户端"
    phase: str | None = None
    queue_id: int | None = None
    champ_select: ChampSelectState | None = None
    game_id: int = 0  # 正在打的这一局的编号，打完以后靠它认是哪一局
    seats: tuple[Seat, ...] = ()  # 这一局里的其他人；打开了「查战绩」才读
    live: LiveState | None = None
    owned_champions: set[int] | None = None
    tft_open: bool = False  # 开着云顶的独立客户端（和英雄联盟客户端是两个程序）
    mode: str | None = None  # game.mode：aram / tft / other；None 是还不知道

    def detect(self, aram_queues: list[int], tft_queues: list[int]) -> str | None:
        """英雄联盟客户端里正在排或正在打的优先；那边闲着、又开着云顶客户端，就当作在玩云顶。"""
        mode = detect_mode(self.live.game_mode if self.live else None, self.queue_id, aram_queues, tft_queues)
        return TFT if mode is None and self.tft_open and not self.in_game else mode

    @property
    def in_game(self) -> bool:
        """正在对局中。客户端被关掉时读不到阶段，但游戏内接口还在，也算。"""
        return self.phase in IN_GAME_PHASES or (self.phase is None and self.live is not None)

    @property
    def status_text(self) -> str:
        if self.tft_open and not self.lcu_connected:
            return "云顶客户端已打开"
        phase = PHASE_LABELS.get(self.phase or "", self.phase or "")
        if phase and self.mode and self.phase not in POST_GAME_PHASES - {"Lobby"}:
            phase = f"{MODE_LABELS[self.mode]}{phase}"
        return self.lcu_message + (f"，{phase}" if phase else "")

    def is_mayhem(self, queue_ids: list[int]) -> bool:
        """当前对局是否为海克斯大乱斗：游戏模式为 KIWI，或队列在给定的列表里；都不知道时当作是。"""
        if self.live and self.live.game_mode == MAYHEM_GAME_MODE:
            return True
        if self.queue_id is not None:
            return self.queue_id in queue_ids
        return not (self.live and self.live.game_mode)


@dataclass
class SelectionView:
    """一次选海克斯：识别到的卡片和对应的建议。"""

    advice: SelectionAdvice
    cards: tuple[DetectedCard, ...]
    window: Rect | None  # 游戏窗口的位置；手动模拟时为空
    missing: int = 0  # 有几张没认出来
    timestamp: float = field(default_factory=time.time)
