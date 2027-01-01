"""路飞离线语音队列与播报文本整理测试（不触发真实系统发声）。"""

from __future__ import annotations

import threading

from grandmaster.system.voice import STALE_SPEECH_S, VoiceSpeaker, normalize_speech


class _FakeBackend:
    def __init__(self, hold: threading.Event | None = None) -> None:
        self.spoken: list[tuple[str, int, int, bool]] = []
        self.cancelled = 0
        self.closed = False
        self.hold = hold
        self.started = threading.Event()
        self.done = threading.Event()

    def speak(self, text: str, rate: int, volume: int, urgent: bool) -> None:
        self.started.set()
        if self.hold is not None:
            self.hold.wait(2.0)
        self.spoken.append((text, rate, volume, urgent))
        self.done.set()

    def cancel(self) -> None:
        self.cancelled += 1

    def close(self) -> None:
        self.closed = True


def test_normalize_speech_formats_tft_terms():
    assert normalize_speech("4-2 追 3★ 主 C，补 EHP · 破抗/重伤") == "4杠2 追 三星 主C，补 有效血量，破抗或重伤"
    assert normalize_speech("  ") == ""


def test_voice_speaker_respects_level_and_force():
    be = _FakeBackend()
    sp = VoiceSpeaker(enabled=True, level="urgent", rate=1, volume=80, backend=be)
    try:
        assert not sp.say("普通补充", weight=1)
        assert not sp.say("关键节奏", weight=2)
        assert sp.say("血量跌破40", weight=3)
        assert be.done.wait(2.0)
        assert be.spoken[-1] == ("血量跌破40", 1, 80, True)

        sp.configure(enabled=False, level="all", rate=0, volume=70)
        assert be.cancelled == 1
        assert not sp.say("关掉后不该播报", weight=3)

        be.done.clear()
        assert sp.say("试听一句", weight=2, force=True)
        assert be.done.wait(2.0)
        assert be.spoken[-1][0] == "试听一句"
    finally:
        sp.close()
        assert be.closed


def test_urgent_preempts_queued_normal_speech():
    hold = threading.Event()
    second_done = threading.Event()
    be = _FakeBackend(hold=hold)
    orig_speak = be.speak

    def wrapped_speak(text: str, rate: int, volume: int, urgent: bool) -> None:
        orig_speak(text, rate, volume, urgent)
        if len(be.spoken) >= 2:
            second_done.set()

    be.speak = wrapped_speak  # type: ignore[method-assign]
    sp = VoiceSpeaker(enabled=True, level="all", rate=2, volume=90, backend=be)
    try:
        assert sp.say("第一句正在念", weight=2)
        assert be.started.wait(2.0)
        assert sp.say("排队普通句1", weight=1)
        assert sp.say("排队普通句2", weight=2)
        assert sp.say("对手双两星紧急提醒", weight=3, urgent=True)
        hold.set()
        assert second_done.wait(2.0)
        texts = [t for t, *_ in be.spoken]
        assert texts == ["第一句正在念", "对手双两星紧急提醒"]
        assert be.spoken[1][3] is True
    finally:
        hold.set()
        sp.close()


def test_stale_non_urgent_speech_is_dropped():
    now = [100.0]
    hold = threading.Event()
    be = _FakeBackend(hold=hold)
    sp = VoiceSpeaker(enabled=True, level="all", backend=be, clock=lambda: now[0])
    try:
        assert sp.say("第一句", weight=2)
        assert be.started.wait(2.0)
        assert sp.say("太晚才轮到的旧消息", weight=2)
        now[0] += STALE_SPEECH_S + 2.0
        hold.set()
        sp.close()
        assert [t for t, *_ in be.spoken] == ["第一句"]
    finally:
        hold.set()
        sp.close()
