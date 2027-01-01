"""记录自己的云顶对局：局中读选海克斯界面上的名字，和自己的金币、等级、血量；平时从客户端读自己的战绩。

只记，不给建议。默认开启，设置 ``tft_record`` 关掉以后不截屏、不读战绩，什么都不做。
只在云顶窗口是当前窗口时截屏，免得截到别的程序。每看一眼就把看到的递出去（``seen``），桌宠靠它知道打到哪了，不另外截屏。
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from grandmaster.config import Settings, app_data_dir
from grandmaster.data.bundled import bundled_icons_dir
from grandmaster.data.icon_urls import icon_file_name
from grandmaster.data.tft import Catalog
from grandmaster.data.tft.battle_capture import BattleCaptureStore
from grandmaster.data.tft.details import DetailStore
from grandmaster.data.tft.history import Found, read_history
from grandmaster.data.tft.journal import MAX_GAMES, Journal, Round, Track
from grandmaster.data.tft.shots import Shot, ShotStore
from grandmaster.engine.tft.double_two_star import DoubleTwoStarAlert, DoubleTwoStarTracker
from grandmaster.game.lcu import LcuClient
from grandmaster.game.tft_client import GAME_EXE, LAUNCHER_EXE, parse_command_line
from grandmaster.geometry import Rect
from grandmaster.services.game_watcher import GameWatcher
from grandmaster.services.tft.choices import ChoiceTracker
from grandmaster.services.tft.rounds import RoundLog
from grandmaster.services.tft.service import TftService
from grandmaster.services.workers import Workers
from grandmaster.system.log import unexpected
from grandmaster.system.process import command_line, process_ids
from grandmaster.system.windows import cursor_position, foreground_window
from grandmaster.vision.capture import grab
from grandmaster.vision.matcher import AugmentMatcher, tft_family, tft_key, tft_marks
from grandmaster.services.tft.capture_extras import extract_capture_extras, resolve_icon_paths
from grandmaster.vision.tft.board import IconTemplates, _detect_bars, normalize_frame
from grandmaster.vision.tft.cards import Choice, TftScanner, card_at
from grandmaster.vision.tft.hud import Hud, HudReader
from grandmaster.vision.tft.lobby import read_lobby_snapshot
from grandmaster.vision.tft.two_star_watch import ToastTemplates, detect_synthesis_toasts

TICK_MS = 100
IDLE_GAP_S = 0.5  # 没在选海克斯、数字也没变时，隔这么久看一眼
CAPTURE_FAST_GAP_S = 0.35  # 开启战斗采集且处于备战/刚开打精修窗口时，提高采样率以抓住开打前 0.5 秒帧
TOAST_GAP_S = 0.9  # 扫描右侧二星播报的最小间隔（播报停留 4~5 秒，1 秒扫一次足够）
HISTORY_GAP_S = 180
PID_GAP_S = 5.0


@dataclass(frozen=True)
class Look:
    """看了一眼云顶的画面。"""

    window: Rect  # 游戏窗口在哪（物理像素）
    choosing: bool = False  # 正摆着几张海克斯
    began: float = 0.0  # 这一局是什么时候开始看到的，也当编号用
    now: Round | None = None  # 这个回合认准了的数字。不在对局画面里时没有


class TftRecorder(QObject):
    changed = Signal()  # 多了对局或选择，或者状态变了
    seen = Signal(object)  # Look | None，每看一眼发一次。云顶不在最前面时是 None
    doubleTwoStarAlert = Signal(object)  # DoubleTwoStarAlert，发现对手有两个两星同弈子

    _looked = Signal(object, object, object, object)  # Choice | None、鼠标位置、Hud | None、游戏窗口 Rect | None
    _captured = Signal()  # 后台采到一帧备战/侦查/开打/结束画面后通知界面刷新计数
    _alerted = Signal(object, object, float, object)  # toasts, Catalog, ts, row_levels dict
    _history = Signal(object, str, bool)  # Found | None、出了什么问题、是不是玩家自己点的

    def __init__(self, settings: Settings, workers: Workers, game: GameWatcher, ocr: Callable[[], object | None], tft: TftService,
                 parent: QObject | None = None, path: Path | None = None) -> None:
        super().__init__(parent)
        self.settings, self.workers, self.game, self.ocr, self.tft = settings, workers, game, ocr, tft
        self.journal = Journal(path or app_data_dir() / "tft-journal.json")
        self.details = DetailStore(self.journal.path.with_name("tft-details.json"))  # 伤害、羁绊这些，按对局编号找
        self.shots = ShotStore(self.journal.path.with_name("tft-shots.json"))  # 局内通过路飞截下的画面，按时间配对局
        self.battle_captures = BattleCaptureStore(self.journal.path.with_name("tft-battles"))  # 每回合开打与结束画面
        self.problem = ""  # 战绩读不到的原因，正常时为空
        self.digging = False  # 玩家点了重新读，正在往前翻
        self.tracker = ChoiceTracker()
        self.rounds = RoundLog()
        self._toast_tracker = DoubleTwoStarTracker()
        self._toast_tpl_key: tuple[str, str, int] | None = None
        self._toast_templates: ToastTemplates | None = None
        self._cap_tpl_key: tuple[str, str, int] | None = None
        self._cap_templates: IconTemplates | None = None
        self._scanner: TftScanner | None = None  # 没有识别组件或海克斯名单时没有，只记数字
        self._hud = HudReader()
        self._ids: list[str] = []  # 识别用的编号 → 海克斯编号
        self._made_for: tuple | None = None
        self._busy = self._reading = self._stopped = False
        self._last_look = self._last_toast = self._last_history = 0.0
        self._game_pids: tuple[float, list[int]] = (0.0, [])
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self.tick)
        self._looked.connect(self._on_looked)
        self._captured.connect(self.changed.emit)
        self._alerted.connect(self._on_toasts)
        self._history.connect(self._on_history)

    def start(self) -> None:
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()
        self._stopped = True
        self._keep(self.rounds.miss(math.inf))  # 一局没打完就关程序，记到哪算哪

    def set_enabled(self, on: bool) -> None:
        self.settings.tft_record = on
        self.settings.save()
        self._last_history = 0.0
        self.problem = ""
        if on:
            self.tft.start()  # 要有海克斯名单才认得出
        else:
            self._keep(self.rounds.miss(math.inf))
        self.changed.emit()

    def set_capture_battles(self, on: bool) -> None:
        self.settings.tft_capture_battles = on
        if on and not self.settings.tft_record:
            self.set_enabled(True)
            return
        self.settings.save()
        if not on:
            self.battle_captures.reset_session()
        self.changed.emit()

    def clear_battle_captures(self) -> None:
        self.battle_captures.clear()
        self.changed.emit()

    def preview_double_two_star_alert(self) -> None:
        """在设置页点「试看提醒」时发出一条演示用的追三强提醒。"""
        catalog = self.tft.catalog
        unit = None
        if catalog is not None:
            for cost in (4, 3, 5, 2, 1):
                unit = next((u for u in catalog.units.values() if u.cost == cost), None)
                if unit is not None:
                    break
        alert = DoubleTwoStarAlert(
            unit_id=unit.id if unit else "demo_unit",
            unit_name=unit.name if unit else "阿狸",
            cost=unit.cost if unit else 4,
            icon=unit.icon if unit else "",
            count=2,
            source="demo",
            player_tag="对手 #3",
            at=time.time(),
        )
        self.doubleTwoStarAlert.emit(alert)

    @property
    def status(self) -> str:
        """现在能不能记，写给玩家看。"""
        if not self.settings.tft_record:
            return "没有打开记录"
        if not self.game.snapshot.tft_open:
            return "打开云顶客户端后开始记录"
        if self.digging:
            return "正在读战绩，往前翻到这个赛季开头"
        if self.ocr() is None:
            return "文字识别不可用，记不了海克斯；金币、等级、血量照常记录"
        return self.problem or "正在记录"

    # ------------------------------------------------------------------ 时机
    def tick(self) -> None:
        if not self.settings.tft_record or not self.game.snapshot.tft_open:
            return
        now = time.time()
        if not self._reading and now - self._last_history >= HISTORY_GAP_S:
            self.read_history()
        soon = self.tracker.active or self.rounds.unsure
        fast_cap = self.settings.tft_capture_battles and self.battle_captures.wants_fast_poll
        gap = 0.0 if soon else (CAPTURE_FAST_GAP_S if fast_cap else IDLE_GAP_S)
        if not self._busy and now - self._last_look >= gap:
            self._prepare()
            self._busy, self._last_look = True, now
            cur = self.rounds.current
            began = cur[0] if cur is not None else 0.0
            toast_cat = None
            if self.settings.tft_double_two_star_alert and self.tft.catalog is not None and now - self._last_toast >= TOAST_GAP_S:
                self._last_toast = now
                toast_cat = self.tft.catalog
            self.workers.ocr.submit(
                self._look,
                self._scanner,
                self._hud,
                self.settings.tft_capture_battles,
                began,
                toast_cat,
                self.tft.catalog if self.settings.tft_capture_battles else None,
                self.current_augments() if self.settings.tft_capture_battles else (),
            )

    def _prepare(self) -> None:
        """识别引擎或海克斯名单变了，重新准备一个。"""
        backend, catalog = self.ocr(), self.tft.catalog
        if catalog is None:
            self.tft.start()
        if backend is None or catalog is None:
            self._scanner = self._made_for = None
        elif self._made_for != (id(backend), id(catalog)):
            self._made_for = (id(backend), id(catalog))
            self._scanner, self._ids = make_scanner(backend, catalog)
            self.tracker = ChoiceTracker(catalog.set_no or 0)

    def _toast_templates_for(self, catalog: Catalog) -> ToastTemplates:
        key = (catalog.season, catalog.patch, len(catalog.units))
        if key != self._toast_tpl_key or self._toast_templates is None:
            dirs = [d for d in (bundled_icons_dir(), self.settings.resolved_data_dir() / "icons") if d is not None]
            self._toast_tpl_key = key
            self._toast_templates = ToastTemplates(resolve_icon_paths(dirs, {u.id: u.icon for u in catalog.units.values()}))
        return self._toast_templates

    def _capture_templates_for(self, catalog: Catalog | None) -> IconTemplates | None:
        if catalog is None:
            return None
        key = (catalog.season, catalog.patch, len(catalog.traits))
        if key != self._cap_tpl_key or self._cap_templates is None:
            dirs = [d for d in (bundled_icons_dir(), self.settings.resolved_data_dir() / "icons") if d is not None]
            self._cap_tpl_key = key
            self._cap_templates = IconTemplates(
                {},
                resolve_icon_paths(dirs, {u.id: u.icon for u in catalog.units.values()}),
                resolve_icon_paths(dirs, {t.id: t.icon for t in catalog.traits.values()}),
            )
        return self._cap_templates

    # ------------------------------------------------------------------ 看屏幕（后台线程）
    def _look(
        self,
        scanner: TftScanner | None,
        hud: HudReader | None,
        capture_battles: bool = False,
        began_hint: float = 0.0,
        toast_catalog: Catalog | None = None,
        capture_catalog: Catalog | None = None,
        augments: tuple[str, ...] = (),
    ) -> None:
        choice = cursor = numbers = rect = None
        captured = False
        toasts = ()
        row_levels: dict[int, int] = {}
        try:
            window = foreground_window()
            if window is not None and window.pid in self._pids():
                rect = window.rect
                cursor = cursor_position()
                choice = scanner.look(window.rect) if scanner else None
                numbers = None if (choice or hud is None) else hud.look(window.rect)
                need_capture = bool(capture_battles and choice is None and numbers is not None and numbers.stage)
                tpls = self._toast_templates_for(toast_catalog) if (toast_catalog is not None and choice is None) else None
                need_toast = bool(tpls is not None and tpls.units)
                if need_capture or need_toast:
                    frame = grab(window.rect)
                    if frame is not None:
                        norm = normalize_frame(frame)
                        extras = None
                        if need_capture:
                            bars = _detect_bars(norm)
                            extras = extract_capture_extras(frame, capture_catalog, self._capture_templates_for(capture_catalog), norm_frame=norm)
                            ev = self.battle_captures.observe(
                                frame, game_id=began_hint, stage=numbers.stage, bars=bars,
                                hp=numbers.hp, gold=numbers.gold, level=numbers.level,
                                augments=augments, lobby_levels=extras.lobby.levels_list(),
                                streak=extras.lobby.streak, streak_kind=extras.lobby.streak_kind,
                                shop=extras.shop, bench_count=extras.bench_count,
                                traits=extras.traits, damage_panel=extras.damage_panel,
                            )
                            captured = ev is not None
                        if need_toast and tpls is not None:
                            toasts = detect_synthesis_toasts(frame, tpls, window=window.rect)
                            if toasts:
                                lob = extras.lobby if extras is not None else read_lobby_snapshot(norm, native=frame)
                                row_levels = {p.row: p.level for p in lob.players if p.level is not None}
        except Exception as exc:  # 截屏偶尔会失败，下次再看
            unexpected("看云顶的画面", exc)
        self._looked.emit(choice, cursor, numbers, rect)
        if captured:
            self._captured.emit()
        if toasts and toast_catalog is not None:
            self._alerted.emit(toasts, toast_catalog, time.time(), row_levels)

    def _on_toasts(self, toasts, catalog: Catalog, at: float, row_levels: dict[int, int] | None = None) -> None:
        cur = self.rounds.current
        game_id = cur[0] if cur is not None else 0.0
        for alert in self._toast_tracker.observe(toasts, catalog, at, game_id=game_id, row_levels=row_levels):
            self.doubleTwoStarAlert.emit(alert)

    def _pids(self) -> list[int]:
        at, pids = self._game_pids
        if time.time() - at > PID_GAP_S:
            pids = process_ids(GAME_EXE)
            self._game_pids = (time.time(), pids)
        return pids

    def _on_looked(self, choice: Choice | None, cursor: tuple[int, int] | None, numbers: Hud | None, window: Rect | None) -> None:
        self._busy = False
        self._note(choice, cursor, numbers)
        if window is None:
            self.seen.emit(None)
            return
        began, now = self.rounds.current or (0.0, None)
        if numbers is None or now is None or now.stage != numbers.stage:  # 回合号还没认准时，手上的还是上一局、上一回合的
            began, now = 0.0, None
        self.seen.emit(Look(window, choice is not None, began, now))

    def _note(self, choice: Choice | None, cursor: tuple[int, int] | None, numbers: Hud | None) -> None:
        """把这一眼看到的记下来。"""
        now = time.time()
        if choice is not None:
            names = tuple(self._ids[n] if n is not None else "" for n in choice.names)
            self.tracker.see(names, choice.stage, card_at(choice.window, cursor), now)
            return
        offer = self.tracker.miss(now)
        if offer is not None:
            self.journal.put_offer(offer)
            self.changed.emit()
        if numbers is not None:  # 每过一个回合存一次，这时还没打完，页面上没有这一局，不用刷新
            self._keep(self.rounds.see(numbers.stage, numbers.gold, numbers.level, numbers.hp, now))
        elif self._keep(self.rounds.miss(now)):
            self.changed.emit()

    def _keep(self, track: Track | None) -> bool:
        if track is not None:
            self.journal.put_track(track)
        return track is not None

    # ------------------------------------------------------------------ 自己的战绩
    def read_history(self, everything: bool = False) -> None:
        """everything：玩家自己点的，一直翻到这个赛季开头；平时翻到上次记到的那一局就停。"""
        if self.digging or self._reading and not everything:
            return
        self._reading, self._last_history = True, time.time()
        if everything:
            self.digging = True
            self.changed.emit()
        last = self.journal.games[0].end if self.journal.games else 0.0
        # 客户端要去它的服务器上取，有时要等几秒，所以不占读客户端的那个线程
        self.workers.net.submit(self._read_history, last, self.journal.cleared, everything)

    def _read_history(self, last: float, cleared: float, everything: bool) -> None:
        """后台线程。"""
        found, problem = None, ""
        try:
            creds = next((c for pid in process_ids(LAUNCHER_EXE) if (c := parse_command_line(command_line(pid)))), None)
            if creds is None:
                problem = "没有读到云顶客户端的连接信息，试试用管理员身份运行本程序"
            else:
                found = read_history(LcuClient(creds, timeout=8.0), last, cleared, everything, lambda: not self._stopped)
                if found is None:
                    problem = "云顶客户端没有返回战绩，登录后过一会儿再试"
                elif found.cut:
                    problem = "更早的对局没有读完，过一会儿点「重新读战绩」再读一次"
        except Exception as exc:
            unexpected("读云顶的战绩", exc)
            problem = f"读战绩出错：{exc.__class__.__name__}"
        self._history.emit(found, problem, everything)

    def _on_history(self, found: Found | None, problem: str, asked: bool) -> None:
        """以前记过的对局，只要客户端里还翻得到，伤害、羁绊这些也会补上。"""
        self._reading = False
        before, self.problem = self.problem, problem
        new = more = False
        if found is not None:
            new = self.journal.add_games(found.games)
            more = self.details.put(found.details, {g.id for g in self.journal.games})
            if len(self.journal.games) == MAX_GAMES:
                self.shots.prune(self.journal.games[-1].start)
        if asked:
            self.digging = False
        if new or more or asked or before != problem:
            self.changed.emit()

    # ------------------------------------------------------------------ 玩家的操作
    @property
    def current_stage(self) -> str:
        """当前这一局读到的最新回合号；没有时为空。"""
        cur = self.rounds.current
        return cur[1].stage if cur is not None else ""

    def current_augments(self) -> tuple[str, ...]:
        """返回当前进行中这一局已选的海克斯编号（最多 3 个，按出现先后排序）。"""
        cur = self.rounds.current
        since = (cur[0] - 60.0) if cur is not None else (time.time() - 2700.0)
        picked: list[str] = []
        for o in sorted(self.journal.offers, key=lambda x: x.at):
            if o.at >= since and o.picked and o.picked not in picked:
                picked.append(o.picked)
        return tuple(picked[:3])

    def record_shot(self, at: float, path: Path, stage: str = "") -> Shot:
        """把局内截下的画面挂到云顶记录里，赛后按时间自动归到这一局。"""
        shot = Shot(at, str(path), stage or self.current_stage)
        self.shots.add(shot)
        self.changed.emit()
        return shot

    def pick(self, at: float, augment: str) -> None:
        self.journal.pick(at, augment)
        self.changed.emit()

    def clear(self) -> None:
        self.journal.clear(time.time())
        self.details.clear()
        self.shots.clear()
        self.rounds = RoundLog()
        self._toast_tracker.reset()
        self.changed.emit()


def make_scanner(backend, catalog: Catalog, grabber=grab) -> tuple[TftScanner, list[str]]:
    """识别器，和它给出的编号各是哪个海克斯。"""
    ids, names = augment_names(catalog)
    return TftScanner(backend, AugmentMatcher(names, key=tft_key, marks=tft_marks, family=tft_family), grabber), ids


def augment_names(catalog: Catalog) -> tuple[list[str], dict[int, str]]:
    """识别用的名单。名字一模一样的只留第一个：画面上分不出来。

    别名也认，除非和某个名字只差罗马数字（「盲盒」和「盲盒 I」）：那多半是数字没读到，认了会记错。
    """
    first: dict[str, str] = {}
    for a in catalog.augments.values():
        first.setdefault(a.name.strip(), a.id)
    families = {tft_family(tft_key(name)) for name in first}
    for a in catalog.augments.values():
        if a.aka and tft_family(tft_key(a.aka)) not in families:
            first.setdefault(a.aka.strip(), a.id)
    return list(first.values()), dict(enumerate(first))
