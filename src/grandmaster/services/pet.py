"""路飞桌宠的按键菜单与一键截游戏画面服务。

- 按住菜单键（默认 F7）在鼠标旁展开动作列表，鼠标滑到要用的按钮上松开即触发，零点击不抢焦点。
- 截图在后台线程执行，保存为 PNG 并传回主线程写入剪贴板；云顶对局中的截图自动关联到当前对局记录。
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Collection
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from grandmaster.config import ARAM, TFT, Settings
from grandmaster.geometry import Rect
from grandmaster.services.game_watcher import GameWatcher
from grandmaster.services.models import ClientSnapshot
from grandmaster.services.workers import Workers
from grandmaster.system.log import log, unexpected
from grandmaster.system.pet_keys import DEMO, PetKeys
from grandmaster.system.voice import VoiceSpeaker
from grandmaster.system.windows import (
    CLIENT_WINDOW_CLASS,
    GAME_WINDOW_CLASS,
    TFT_WINDOW_CLASS,
    foreground_window,
    window_info,
)
from grandmaster.vision.capture import grab, primary_monitor

PID_GAP_S = 5.0


@dataclass(frozen=True)
class PetAction:
    """路飞菜单里的一条快捷动作。"""

    id: str
    label: str
    hint: str = ""


class PetService(QObject):
    changed = Signal()  # 菜单打开、收起或设置变化
    triggered = Signal(str, str)  # action_id, where（tft / aram / demo）
    screenshotTaken = Signal(object, object, str, str, str)  # path | None, PIL.Image | None, where, stage, error
    tftShotCaptured = Signal(float, object, str)  # at, Path, stage（由 Controller 挂到云顶对局记录）

    _opened = Signal(str)
    _released = Signal()
    _cancelled = Signal()
    _captured = Signal(float, object, object, str, str, str)

    def __init__(
        self,
        settings: Settings,
        workers: Workers,
        game: GameWatcher,
        parent: QObject | None = None,
        tft_pids: Callable[[], Collection[int]] = tuple,
        grabber: Callable[[Rect], object] = grab,
        speaker: VoiceSpeaker | None = None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings
        self.workers = workers
        self.game = game
        self._tft_pids_fn = tft_pids
        self._grab = grabber
        self.voice = speaker or VoiceSpeaker(
            enabled=settings.tft_pet_voice,
            level=settings.tft_pet_voice_level,
            rate=settings.tft_pet_voice_rate,
            volume=settings.tft_pet_voice_volume,
        )
        self._pid_cache: tuple[float, tuple[int, ...]] = (0.0, ())
        self._provider: Callable[[str], list[PetAction]] = lambda _where: []
        self.where = ""
        self.holding = False
        self.pointed = -1
        self.actions: list[PetAction] = []
        self.last = ""
        self._demo = False
        self._tft_active = False
        self._capturing = False
        self._keys: PetKeys | None = None

        self._opened.connect(self._on_open)
        self._released.connect(self._on_release)
        self._cancelled.connect(self._close)
        self._captured.connect(self._on_captured)
        game.changed.connect(self._on_client)

    def set_actions_provider(self, provider: Callable[[str], list[PetAction]]) -> None:
        self._provider = provider

    def start(self) -> None:
        if self._keys is None:
            self._keys = PetKeys(
                self.settings.pet_key,
                self._opened.emit,
                self._released.emit,
                self._cancelled.emit,
                self._cached_tft_pids,
            )
            self._sync_keys()
            self._keys.start()

    def _stop_keys(self) -> None:
        if self._keys is not None:
            self._keys.stop()
            self._keys = None
        self._close()

    def stop(self) -> None:
        self._stop_keys()
        self.voice.close()

    def set_key(self, key: str) -> None:
        self.settings.pet_key = key
        self.settings.save()
        if self._keys is not None:
            self._stop_keys()
            self.start()
        self.changed.emit()

    def sync_voice(self) -> None:
        """把设置里的语音开关、播报范围与语速同步到后台离线语音线程。"""
        self.voice.configure(
            enabled=self.settings.tft_pet_voice,
            level=self.settings.tft_pet_voice_level,
            rate=self.settings.tft_pet_voice_rate,
            volume=self.settings.tft_pet_voice_volume,
        )

    def speak(self, text: str, *, weight: int = 2, urgent: bool = False, force: bool = False) -> bool:
        return self.voice.say(text, weight=weight, urgent=urgent, force=force)

    def test_voice(self) -> bool:
        """在设置页试听一条云顶高手语音提醒。"""
        self.sync_voice()
        return self.voice.say("进4阶段补齐破抗和重伤，盯紧潜在3家调站位", weight=3, urgent=True, force=True)

    def set_demo(self, on: bool) -> None:
        self._demo = on
        self._sync_keys()

    def set_tft_active(self, on: bool) -> None:
        if self._tft_active != on:
            self._tft_active = on
            self._sync_keys()

    def update_places(self) -> None:
        self._sync_keys()

    def _cached_tft_pids(self) -> tuple[int, ...]:
        now = time.monotonic()
        at, pids = self._pid_cache
        if now - at > PID_GAP_S:
            pids = tuple(self._tft_pids_fn())
            self._pid_cache = (now, pids)
        return pids

    def _places(self, snap: ClientSnapshot) -> frozenset[str]:
        places: set[str] = set()
        if self.settings.aram_pet and snap.in_game and snap.mode != TFT:
            places.add(ARAM)
        if self.settings.tft_pet and (snap.tft_open or self._tft_active):
            places.add(TFT)
        return frozenset(places)

    def _sync_keys(self) -> None:
        if self._keys is not None:
            self._keys.demo = self._demo
            self._keys.places = self._places(self.game.snapshot)

    def _on_client(self, _snap: ClientSnapshot, _prev: ClientSnapshot) -> None:
        self._sync_keys()

    # ------------------------------------------------------------------ 菜单状态
    def _on_open(self, where: str) -> None:
        actions = list(self._provider(where))
        if not actions:
            return
        self.where = where
        self.holding = True
        self.pointed = -1
        self.actions = actions
        self.last = f"{time.strftime('%H:%M')} 打开菜单（{where}）"
        self.changed.emit()

    def point(self, index: int) -> None:
        self.pointed = index

    def _on_release(self) -> None:
        if not self.holding:
            return
        where, index, actions = self.where, self.pointed, list(self.actions)
        self._close()
        if 0 <= index < len(actions):
            action = actions[index]
            self.last = f"{time.strftime('%H:%M')} 触发：{action.label}"
            self.triggered.emit(action.id, where)

    def _close(self) -> None:
        if self.holding or self.where:
            self.where = ""
            self.holding = False
            self.pointed = -1
            self.actions = []
            self.changed.emit()

    # ------------------------------------------------------------------ 一键截游戏画面
    def capture_window(self, where: str, window: Rect | None = None, stage: str = "") -> None:
        """截取当前游戏窗口（不含路飞与悬浮窗），存成 PNG 并通知界面写入剪贴板。"""
        if self._capturing:
            return
        self._capturing = True
        folder = self.settings.resolved_screenshot_dir()
        at = time.time()
        self.workers.report.submit(self._do_capture, at, where, window, stage, folder)

    def _resolve_rect(self, where: str, window: Rect | None) -> Rect | None:
        if window is not None and window.width > 0 and window.height > 0:
            return window
        if where == ARAM:
            found = window_info(GAME_WINDOW_CLASS)
            if found is not None:
                return found.rect
        elif where == TFT:
            found = window_info(TFT_WINDOW_CLASS)
            if found is not None:
                return found.rect
            fg = foreground_window()
            if fg is not None and fg.pid in self._cached_tft_pids():
                return fg.rect
        for cls in (GAME_WINDOW_CLASS, TFT_WINDOW_CLASS, CLIENT_WINDOW_CLASS):
            found = window_info(cls)
            if found is not None and found.foreground:
                return found.rect
        return primary_monitor() if where == DEMO else None

    def _do_capture(self, at: float, where: str, window: Rect | None, stage: str, folder: Path) -> None:
        try:
            rect = self._resolve_rect(where, window)
            if rect is None:
                self._captured.emit(at, None, None, where, stage, "没有找到游戏窗口")
                return
            img = self._grab(rect)
            folder.mkdir(parents=True, exist_ok=True)
            path = _unique_path(folder, _shot_filename(at, where, stage))
            img.save(path, "PNG")
            log.info("路飞截图已保存：%s", path)
            self._captured.emit(at, path, img, where, stage, "")
        except Exception as exc:
            unexpected("路飞截游戏画面", exc)
            self._captured.emit(at, None, None, where, stage, f"截图失败：{exc.__class__.__name__}")

    def _on_captured(self, at: float, path: Path | None, img: object, where: str, stage: str, error: str) -> None:
        self._capturing = False
        if path is not None and not error and where == TFT:
            self.tftShotCaptured.emit(at, path, stage)
        self.screenshotTaken.emit(path, img, where, stage, error)


def _shot_filename(at: float, where: str, stage: str) -> str:
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(at))
    tag = re.sub(r"[^0-9A-Za-z_-]", "", stage)
    suffix = f"-{where}-{tag}" if tag else f"-{where or 'game'}"
    return f"{stamp}{suffix}.png"


def _unique_path(folder: Path, filename: str) -> Path:
    base = folder / filename
    if not base.exists():
        return base
    stem, ext = base.stem, base.suffix
    for i in range(1, 100):
        cand = folder / f"{stem}-{i}{ext}"
        if not cand.exists():
            return cand
    return folder / f"{stem}-{int(time.time() * 1000) % 10000}{ext}"
