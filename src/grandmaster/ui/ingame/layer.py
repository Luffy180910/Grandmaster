"""叠在客户端和游戏上的全部东西：大乱斗的几块面板、快捷发话、按热键存记录时说的那一声、双模式路飞桌宠。

这里是拼装层，负责把云顶和大乱斗的信号、动作菜单和桌宠接在一起。
"""

from __future__ import annotations

from PySide6.QtCore import QObject, QRect, Signal

from grandmaster.config import ARAM, TFT
from grandmaster.engine.tft.augments import augment_group
from grandmaster.engine.tft.board_audit import audit_board
from grandmaster.engine.tft.pet import Chatter, last_place
from grandmaster.services.models import IN_GAME_PHASES
from grandmaster.services.pet import PetAction
from grandmaster.system.windows import window_info
from grandmaster.ui.icons import IconCache
from grandmaster.ui.ingame.aram.hud import AramHud
from grandmaster.ui.ingame.chat import ChatHud
from grandmaster.ui.ingame.feedback import FeedbackHud
from grandmaster.ui.ingame.pet import PetHud
from grandmaster.ui.ingame.tft.hud import TftHud
from grandmaster.ui.theme import Theme


class InGameLayer(QObject):
    showWindowRequested = Signal(str)  # 目标页代号（如 "tft_sim" / "aram" / ""）

    def __init__(self, controller, theme: Theme, icons: IconCache | None = None, window_finder=window_info) -> None:
        """window_finder：按窗口类名找客户端和游戏的窗口，测试时换成假的。"""
        super().__init__()
        self.c = controller
        self.theme = theme.hud()  # 始终是深色，不跟着浅色外观变
        self.aram = AramHud(controller, self.theme, icons, window_finder)
        self.tft = TftHud(controller, self.theme, icons, window_finder)
        self.chat = ChatHud(controller, self.theme, window_finder, self._build_panel)
        self.feedback = FeedbackHud(controller.feedback, self.theme)
        self.pet = PetHud(
            controller,
            self.theme,
            chatter=Chatter(controller.settings.tft_pet_talk),
            last_place_fn=last_place,
            augment_groups_fn=self._tft_augment_groups,
        )
        self.parts = (self.aram, self.tft, self.chat, self.feedback, self.pet)
        self._pet_scan_pending = False

        self.aram.refreshed.connect(self.chat.refresh)
        self.aram.refreshed.connect(self._sync_aram_pet)
        self.tft.alertShown.connect(self._on_double_two_star)
        controller.pet.set_actions_provider(self._pet_actions)
        controller.pet.triggered.connect(self._on_pet_action)
        controller.tft_sim.boardScanned.connect(self._on_tft_scanned)
        controller.tft_sim.failed.connect(self._on_tft_scan_failed)

    def _build_panel(self) -> QRect | None:
        build = self.aram.build
        return build.geometry() if build.isVisible() else None

    def _sync_aram_pet(self) -> None:
        st = self.aram.state()
        in_game = bool(st.ours and st.game and st.game.foreground and (st.phase in IN_GAME_PHASES or st.phase is None))
        rect = st.game.rect if in_game and st.game is not None else None
        self.pet.see_aram(rect, st.choosing, in_game, st.is_dead)

    # ------------------------------------------------------------------ 路飞功能菜单
    def _pet_actions(self, where: str) -> list[PetAction]:
        quiet_label = "恢复说话" if self.pet.quiet_match else "本局先安静"
        if where == ARAM:
            return [
                PetAction("screenshot", "截游戏画面", "存本地 · 剪贴板"),
                PetAction("aram_scan", "识别海克斯", "三选一建议"),
                PetAction("aram_build", "开关出装面板", "局内出装"),
                PetAction("show_window", "打开主窗口", "Grandmaster"),
                PetAction("feedback", "存出错现场", "画面 · 日志"),
                PetAction("toggle_quiet", quiet_label, "桌宠"),
            ]
        return [
            PetAction("screenshot", "截游戏画面", "存本局 · 剪贴板"),
            PetAction("tft_scan_auto", "识盘 · 己方", "对局预测"),
            PetAction("tft_scan_enemy", "识盘 · 敌方", "侦查导入"),
            PetAction("show_window", "打开主窗口", "Grandmaster"),
            PetAction("feedback", "存出错现场", "画面 · 日志"),
            PetAction("toggle_quiet", quiet_label, "桌宠"),
        ]

    def _on_pet_action(self, action_id: str, where: str) -> None:
        if action_id == "screenshot":
            stage = (self.c.journal.current_stage or self.pet.current_stage) if where == TFT else ""
            self.c.pet.capture_window(where, self.pet.current_window_rect, stage)
        elif action_id == "tft_scan_auto":
            self._pet_scan_pending = True
            self.c.tft.start()
            self.c.tft_sim.scan_screen("auto")
            self.pet.announce("正在识别当前棋盘", mood="wow")
        elif action_id == "tft_scan_enemy":
            self._pet_scan_pending = True
            self.c.tft.start()
            self.c.tft_sim.scan_screen("enemy_next")
            self.pet.announce("正在识别敌方棋盘", mood="wow")
        elif action_id == "aram_scan":
            self.c.scan.scan()
            self.pet.announce("正在识别海克斯", mood="wow")
        elif action_id == "aram_build":
            self.aram.toggle_build()
            self.pet.announce("已显示出装面板" if self.aram.pinned else "已收起出装面板", mood="happy")
        elif action_id == "show_window":
            target = "tft_sim" if where == TFT and self.c.tft_sim.latest is not None else where
            self.showWindowRequested.emit(target)
        elif action_id == "feedback":
            self.c.feedback.capture("从路飞菜单记的", by_hand=True)
            self.pet.announce("正在存出错现场", mood="normal")
        elif action_id == "toggle_quiet":
            self.pet.toggle_quiet()

    def _tft_augment_groups(self) -> tuple[str, ...]:
        catalog = self.c.tft.catalog
        if catalog is None:
            return ()
        groups: list[str] = []
        for aid in self.c.journal.current_augments():
            aug = catalog.augment(aid)
            if aug is not None:
                groups.append(augment_group(aug, catalog))
        return tuple(groups)

    def _on_tft_scanned(self, inferred, target: str, summary: str) -> None:
        if not self._pet_scan_pending:
            return
        self._pet_scan_pending = False
        text = summary
        if target == "auto" and inferred is not None and self.c.tft.catalog is not None:
            board = getattr(inferred, "team_a", None)
            if board is not None and board.units:
                audit = audit_board(self.c.tft.catalog, board)
                missing = [c.title.replace("团队", "") for c in audit.checks if c.status != "ok"]
                text = f"{summary}，待补{'、'.join(missing[:2])}" if missing else f"{summary}，战斗闭环齐全"
        self.pet.announce(text, mood="happy", speak=True, weight=2)

    def _on_tft_scan_failed(self, message: str) -> None:
        if self._pet_scan_pending:
            self._pet_scan_pending = False
            self.pet.announce(message, mood="hurt")

    def _on_double_two_star(self, alert) -> None:
        msg = f"注意，对手有 {alert.count} 个两星 {alert.unit_name}，抓紧侦察卡牌"
        if self.pet.pet.isVisible():
            self.pet.announce(msg, mood="wow", speak=True, weight=3, urgent=True)
        elif not self.pet.quiet_match:
            self.c.pet.speak(msg, weight=3, urgent=True)

    def set_accent(self, accent: str) -> None:
        self.theme.set_look(accent, "dark")
        for part in self.parts:
            for w in part.windows():
                if hasattr(w, "recolor"):  # 颜色写在控件自己的样式里，要重新写一遍
                    w.recolor()
                w.update()

    def set_profile(self, nickname: str, avatar: str) -> None:
        self.aram.overlay.set_profile(nickname, avatar)

    def close(self) -> None:
        for part in self.parts:
            part.close()
