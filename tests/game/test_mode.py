"""分清大乱斗和云顶。"""

import pytest

from grandmaster.config import Settings
from grandmaster.game.live import LiveState
from grandmaster.game.mode import detect_mode
from grandmaster.services.models import ClientSnapshot


@pytest.mark.parametrize("game_mode, queue, expected", [
    ("KIWI", None, "aram"), ("TFT", None, "tft"), ("tft", 2400, "tft"), ("CLASSIC", 420, "other"), ("CLASSIC", None, "other"),
    (None, 2400, "aram"), (None, 1100, "tft"), (None, 420, "other"), ("ARAM", 2400, "aram"), (None, None, None), ("", None, None),
])
def test_detect_mode(game_mode, queue, expected):
    assert detect_mode(game_mode, queue) == expected


def test_snapshot_mode_and_status():
    s = Settings()
    snap = ClientSnapshot(lcu_connected=True, lcu_message="客户端已连接", phase="Matchmaking", queue_id=1100)
    snap.mode = snap.detect(s.queue_ids, s.tft_queue_ids)
    assert snap.mode == "tft" and snap.status_text == "客户端已连接，云顶排队中"
    live = ClientSnapshot(live=LiveState("TFT", 60.0, "", "", 1, (), False))
    assert live.detect(s.queue_ids, s.tft_queue_ids) == "tft" and not live.is_mayhem(s.queue_ids)
