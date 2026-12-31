"""叠在客户端和游戏上的：三张卡的提示、几块面板、快捷发话、记下了问题、桌宠。

始终是深色的，所以只出一份；在浅色外观下出，字的颜色跟错了看得出来。
"""

from __future__ import annotations

from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QImage, QPainter

from grandmaster.engine.aram import build_advice
from grandmaster.services.pet import PetAction
from grandmaster.services.quick_chat import NOT_ADMIN
from grandmaster.ui.ingame.pet import Bubble, PetWindow, Pose
from grandmaster.ui.ingame.pet_art import Art
from grandmaster.ui.ingame.pet_menu import PetMenu
from ui_shots.stage import BEHIND, Stage

SCREEN = QRect(0, 0, 1600, 900)


def shoot(stage: Stage) -> None:
    hud = stage.ingame.aram
    hud.timer.stop()  # 不然隔一会儿又按游戏里的状态改回去
    _client_side(stage, hud)
    _in_game(stage, hud)
    _chat(stage)
    stage.ingame.feedback.said.setText("画面和状态存好了")
    stage.shot_panel("hud-feedback", stage.ingame.feedback)
    pet_shot(stage)


def _client_side(stage: Stage, hud) -> None:
    mates = hud.champ.mates.lines
    hud.champ.set_mates([])  # 没打开「查战绩」的
    stage.shot_panel("hud-champ", hud.champ)
    hud.champ.set_mates(mates)
    stage.shot_panel("hud-champ-mates", hud.champ)
    stage.shot_panel("hud-post-game", hud.post_game)


def _in_game(stage: Stage, hud) -> None:
    c = stage.c
    mine = c.coach.champion_id
    advice = build_advice(c.dataset, mine, c.coach.owned_augments, (3046,), c.data.model, enemy_ids=c.coach.enemy_ids())
    hud.build.set_advice(advice, c.dataset.champion_name(mine))
    stage.shot_panel("hud-build", hud.build)
    hud.build.set_first(["考尔菲德的战锤", "荧尘"])
    stage.shot_panel("hud-build-start", hud.build)
    left, right = hud.loading
    for name, panel, width in (("left", left, 300), ("right", right, 300), ("narrow", right, 200)):  # 最宽的，和小窗口里最窄的
        panel.WIDTH = width
        panel.setFixedWidth(width)
        stage.shot_panel(f"hud-loading-{name}", panel)


def _chat(stage: Stage) -> None:
    chat = stage.ingame.chat.panel
    chat.open_menu(["长" * 40, *stage.c.chat.lines[1:]], SCREEN, stage.c.chat.all_lines)
    chat.all_phrases.mark(1)
    stage.shot_panel("hud-chat", chat)
    chat.show_note(NOT_ADMIN, SCREEN, None)
    stage.shot_panel("hud-chat-note", chat)


def overlay_shot(stage: Stage, overlay, layout, window, name: str) -> None:
    """游戏内的提示叠在几张空白卡片上，看位置合不合适。"""
    img = QImage(window.width, window.height, QImage.Format_RGB32)
    img.fill(QColor("#2C2038"))
    p = QPainter(img)
    for i in range(layout.count):
        c = layout.card(window, i)
        p.fillRect(int(c.x), int(c.y), int(c.w), int(c.h), QColor("#8B8B8B"))
        p.fillRect(int(c.x) + 21, int(c.y) + 21, int(c.w) - 42, int(c.h) - 42, QColor("#010F10"))
        p.fillRect(int(c.cx) - 50, 435, 100, 20, QColor("#F0ECDE"))  # 名字
        for k in range(3):  # 说明文字
            p.fillRect(int(c.cx) - 115, 500 + k * 24, 230, 10, QColor("#7A8A88"))
    p.drawPixmap(0, 0, overlay.grab())
    p.end()
    stage.save(img.copy(230, 0, 1460, 760), name)


def pet_shot(stage: Stage) -> None:
    """桌宠的每个样子各画一只：换了图以后看看缺哪张、歪没歪。"""
    pet, bubble = PetWindow(Art()), Bubble(stage.ingame.theme)
    pet.set_cell(pet.art.cell(1.0))
    walk = pet.art.walk or ("stand",)
    rows = ([Pose("stand", active=True), *(Pose(name, active=True) for name in walk), *(Pose(name, left=True, active=True) for name in walk)],
            [*(Pose(mood, active=True) for mood in ("blink", "happy", "hurt", "wow")), Pose(sunk=0.4, active=True), Pose(sunk=0.8, active=True), Pose(), Pose(faint=True)],
            [*(Pose(gold=n * 10, active=True) for n in range(1, 6)), Pose(hp=40, active=True), Pose(hp=20, active=True)])
    w, h = pet.width() + 12, pet.height() + 12
    img = QImage(w * max(map(len, rows)), h * len(rows) + 90, QImage.Format_RGB32)
    img.fill(BEHIND)
    p = QPainter(img)
    for j, row in enumerate(rows):
        for i, pose in enumerate(row):
            pet.set_pose(pose)
            p.drawPixmap(i * w + 6, j * h + 6, pet.grab())
    left = 10
    for text in ("升到 7 级了", "从 52 花到 4，眼睛都没眨"):
        bubble.say(text, 15)
        p.drawPixmap(left, h * len(rows) + 10, bubble.grab())
        left += bubble.width() + 10
    p.end()
    stage.save(img, "hud-pet")
    menu = PetMenu(stage.ingame.theme, lambda _i: None)
    menu.open_menu([
        PetAction("screenshot", "截游戏画面", "存本局 · 剪贴板"),
        PetAction("tft_scan_auto", "识盘 · 己方", "对局预测"),
        PetAction("tft_scan_enemy", "识盘 · 敌方", "侦查导入"),
        PetAction("show_window", "打开主窗口", "Grandmaster"),
        PetAction("feedback", "存出错现场", "画面 · 日志"),
        PetAction("toggle_quiet", "本局先安静", "桌宠"),
    ], SCREEN, "f7")
    menu.actions.mark(0)
    stage.shot_panel("hud-pet-menu", menu)
    menu.close()
