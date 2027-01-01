"""路飞离线语音播报：纯后台线程调用系统内置语音，不联网、不阻塞对局，支持紧急提醒打断。

- Windows：常驻一个隐藏窗口的 PowerShell ``System.Speech.Synthesis.SpeechSynthesizer`` 进程，
  优先选用系统中文发音人，首句后播报延迟极低；紧急提醒自动取消上一句旧播报。
- macOS：开发本机可通过 ``say`` 试听；无头或测试环境自动静默。
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Protocol

LEVEL_MIN_WEIGHT = {"urgent": 3, "key": 2, "all": 1}
STALE_SPEECH_S = 6.0  # 排队超过这么久的普通提醒直接丢弃，不念过时消息
_STAGE_RE = re.compile(r"\b(\d)-(\d)\b")
_PS_SCRIPT = r"""
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$zh = $s.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -like 'zh*' } | Select-Object -First 1
if ($zh) { $s.SelectVoice($zh.VoiceInfo.Name) }
while (($line = [Console]::In.ReadLine()) -ne $null) {
    $parts = $line -split "`t", 4
    if ($parts.Count -lt 4) { continue }
    $rate = [int]$parts[0]
    $vol = [int]$parts[1]
    $urgent = $parts[2] -eq '1'
    $txt = $parts[3]
    if (-not $txt) { continue }
    $s.Rate = [Math]::Max(-10, [Math]::Min(10, $rate))
    $s.Volume = [Math]::Max(0, [Math]::Min(100, $vol))
    if ($urgent) { $s.SpeakAsyncCancelAll() }
    [void]$s.SpeakAsync($txt)
}
$s.Dispose()
""".strip()


def normalize_speech(text: str) -> str:
    """把界面缩写整理成适合中文语音顺口念出来的句子。"""
    clean = re.sub(r"[\r\n\t]+", " ", text).strip()
    clean = _STAGE_RE.sub(r"\1杠\2", clean)
    for src, dst in (
        ("3★", "三星"), ("2★", "两星"), ("1★", "一星"),
        ("主 C", "主C"), ("EHP", "有效血量"), ("Roll EV", "刷新期望"),
        (" · ", "，"), ("·", "，"), ("/", "或"),
    ):
        clean = clean.replace(src, dst)
    return re.sub(r"\s+", " ", clean).strip()


class SpeechBackend(Protocol):
    def speak(self, text: str, rate: int, volume: int, urgent: bool) -> None: ...
    def cancel(self) -> None: ...
    def close(self) -> None: ...


class _NullBackend:
    def speak(self, text: str, rate: int, volume: int, urgent: bool) -> None:
        pass

    def cancel(self) -> None:
        pass

    def close(self) -> None:
        pass


class _WindowsSapiBackend:
    """通过隐藏 PowerShell 常驻 SAPI 语音合成器，零第三方依赖。"""

    def __init__(self) -> None:
        self._proc: subprocess.Popen[str] | None = None

    def _ensure(self) -> subprocess.Popen[str] | None:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
            self._proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", _PS_SCRIPT],
                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                text=True, encoding="utf-8", bufsize=1, creationflags=flags,
            )
            return self._proc
        except OSError:
            self._proc = None
            return None

    def speak(self, text: str, rate: int, volume: int, urgent: bool) -> None:
        proc = self._ensure()
        if proc is None or proc.stdin is None:
            return
        try:
            proc.stdin.write(f"{int(rate)}\t{int(volume)}\t{'1' if urgent else '0'}\t{text}\n")
            proc.stdin.flush()
        except OSError:
            self.close()

    def cancel(self) -> None:
        self.close()

    def close(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        try:
            if proc.stdin is not None:
                proc.stdin.close()
            proc.terminate()
        except OSError:
            pass


class _MacSayBackend:
    """macOS 开发本机试听用，测试环境自动静默。"""

    def __init__(self) -> None:
        self._proc: subprocess.Popen | None = None

    def speak(self, text: str, rate: int, volume: int, urgent: bool) -> None:
        if urgent:
            self.cancel()
        wpm = max(140, min(280, 195 + int(rate) * 20))
        try:
            self._proc = subprocess.Popen(["say", "-r", str(wpm), text], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            self._proc = None

    def cancel(self) -> None:
        proc, self._proc = self._proc, None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass

    def close(self) -> None:
        self.cancel()


def _default_backend() -> SpeechBackend:
    if os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        return _NullBackend()
    if sys.platform == "win32":
        return _WindowsSapiBackend()
    if sys.platform == "darwin":
        return _MacSayBackend()
    return _NullBackend()


@dataclass(frozen=True)
class _Item:
    text: str
    rate: int
    volume: int
    urgent: bool
    at: float


class VoiceSpeaker:
    """非阻塞离线语音队列：紧急提醒插队并打断旧播报，普通提醒自动防积压。"""

    def __init__(
        self,
        *,
        enabled: bool = True,
        level: str = "key",
        rate: int = 1,
        volume: int = 85,
        backend: SpeechBackend | None = None,
        clock=time.monotonic,
    ) -> None:
        self.enabled = enabled
        self.level = level
        self.rate = rate
        self.volume = volume
        self._backend = backend if backend is not None else _default_backend()
        self._clock = clock
        self._queue: deque[_Item] = deque()
        self._cond = threading.Condition()
        self._stopped = False
        self._thread: threading.Thread | None = None

    def configure(self, *, enabled: bool, level: str, rate: int, volume: int = 85) -> None:
        self.enabled = enabled
        self.level = level if level in LEVEL_MIN_WEIGHT else "key"
        self.rate = max(-2, min(4, int(rate)))
        self.volume = max(0, min(100, int(volume)))
        if not enabled:
            self.clear()

    def should_speak(self, weight: int, *, force: bool = False) -> bool:
        if force:
            return True
        if not self.enabled:
            return False
        return weight >= LEVEL_MIN_WEIGHT.get(self.level, 2)

    def say(self, text: str, *, weight: int = 2, urgent: bool = False, force: bool = False) -> bool:
        spoken = normalize_speech(text)
        if not spoken or not self.should_speak(weight, force=force):
            return False
        item = _Item(spoken, self.rate, self.volume, urgent or weight >= 3, self._clock())
        with self._cond:
            if self._stopped:
                return False
            if self._thread is None:
                self._thread = threading.Thread(target=self._loop, name="grandmaster-voice", daemon=True)
                self._thread.start()
            if item.urgent:
                self._queue.clear()
                self._queue.appendleft(item)
            else:
                while len(self._queue) >= 2:
                    self._queue.popleft()
                self._queue.append(item)
            self._cond.notify()
        return True

    def clear(self) -> None:
        with self._cond:
            self._queue.clear()
        self._backend.cancel()

    def close(self) -> None:
        with self._cond:
            self._stopped = True
            self._queue.clear()
            self._cond.notify_all()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(0.5)
        self._backend.close()

    def _loop(self) -> None:
        while True:
            with self._cond:
                while not self._stopped and not self._queue:
                    self._cond.wait()
                if self._stopped:
                    return
                item = self._queue.popleft()
            if not item.urgent and self._clock() - item.at > STALE_SPEECH_S:
                continue
            try:
                self._backend.speak(item.text, item.rate, item.volume, item.urgent)
            except Exception:
                pass
