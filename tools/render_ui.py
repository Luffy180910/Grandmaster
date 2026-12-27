"""把每个页面和游戏内面板渲染成图片，改界面后用来检查效果。

用法：python tools/render_ui.py <aramhex-data 仓库根目录或数据目录> <输出目录> [--icons 图标目录] [--width 1180]
                               [--tft 云顶缓存目录]

不连客户端、不联网，用固定的英雄和海克斯。图标目录由 ``packaging/bundle_data.py --icons`` 生成；
不给的话英雄和海克斯只显示名字的第一个字。云顶缓存目录由 ``grandmaster tft --dir <目录> update`` 生成。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


def data_dir_of(path: Path) -> Path:
    latest = path / "latest.json"
    return path / json.loads(latest.read_text(encoding="utf-8-sig"))["path"] if latest.exists() else path


def cramped(root, theme, where: str) -> list[str]:
    """找出放不下的文字：单行标签和按钮的文字比控件宽、换行标签的高度不够、排行里的名字要省略。"""
    from PySide6.QtGui import QFontMetrics
    from PySide6.QtWidgets import QLabel, QPushButton, QScrollArea

    from grandmaster.ui.widgets.aram.augments import RankList
    from grandmaster.ui.widgets.aram.players import PlayerList, PlayerTable
    from grandmaster.ui.widgets.aram.post_game import GradeList, GradeTable
    from grandmaster.ui.widgets.aram.record import RecordList
    from grandmaster.ui.widgets.basic import ElidedLabel
    from grandmaster.ui.widgets.gear import GearRow
    from grandmaster.ui.widgets.tft.comps import CompRow
    from grandmaster.ui.widgets.tft.data import AUGMENTS, DataRow, cells
    from grandmaster.ui.widgets.tft.items import StrengthRow
    from grandmaster.ui.widgets.tft.table import GroupLabel
    from grandmaster.ui.wording import champion_record_text, kda_text, reasons_text, record_text

    out = []
    for area in root.findChildren(QScrollArea):
        if area.isVisible() and area.widget().width() > area.viewport().width() + 1:
            out.append(f"{where}：页面比窗口宽 {area.widget().width() - area.viewport().width()} 像素，右边会被切掉")
    for lb in root.findChildren(QLabel):
        if not lb.isVisible() or not lb.text() or isinstance(lb, ElidedLabel):
            continue
        if lb.wordWrap():
            need = lb.heightForWidth(lb.width())
            if need > lb.height() + 2:
                out.append(f"{where}：文字高 {need}，只有 {lb.height()}：{lb.text()[:30]}")
        elif max(QFontMetrics(lb.font()).horizontalAdvance(x) for x in lb.text().split("\n")) > lb.width() + 1:
            out.append(f"{where}：文字比标签宽：{lb.text()[:30]}")
    for b in root.findChildren(QPushButton):
        if b.isVisible() and b.sizeHint().width() > b.width() + 1:
            out.append(f"{where}：按钮文字放不下：{b.text()}")

    def tight(what: str, text: str, style: str, room: float, px: int | None = None) -> None:
        if QFontMetrics(theme.font(style, px)).horizontalAdvance(text) > room:
            out.append(f"{where}：{what}要省略：{text}")

    for ranks in root.findChildren(RankList):
        if ranks.isVisible():
            for score, _ in ranks.rows:
                tight("排行里的名字", score.augment.name, "cell", ranks.name_room())
    for mine in root.findChildren(RecordList):
        if mine.isVisible():
            for line in mine.lines:
                tight("战绩里的名字", line.name, "cell", mine.name_width() - 6)
    for people in root.findChildren(PlayerList):  # 名字太长可以省略，战绩不行
        if people.isVisible():
            for line in people.lines:
                tight("战绩", record_text(line.row, short=True), "small", people.record_room())
    for people in root.findChildren(PlayerTable):
        if people.isVisible():
            for line in [x for x in people.lines if x.row.form is not None]:
                room = people.width() - people.LEFT
                tight("场均", kda_text(line.row.form), "small", room - people.MARKS_W)
                tight("英雄战绩", champion_record_text(line.row.form, line.hero), "small", room)
    for table in root.findChildren(GradeTable):
        if table.isVisible():
            for line in table.lines:
                tight("战绩", table.fight_text(line), "small", table.fight_room())
                tight("理由", reasons_text(line.grade, line.hero), "small", table.why_room())
    for table in root.findChildren(GradeList):
        if table.isVisible():
            for line in table.lines:
                tight("战绩", line.fight, "fig-meta", table.FIGHT_W)
                if line.grade.mark:
                    tight("理由", reasons_text(line.grade, line.hero), "small", table.why_room(), 11)
    for row in root.findChildren(CompRow):
        if row.isVisible():
            tight("阵容名", row.info.title, "row-title", row.name_room(), 16)
            tight("阵容名", row.info.sub, "small", row.name_room())
    for row in root.findChildren(GearRow):
        if row.isVisible():
            tight("装备名", row.gear.name, "cell", row.name_room())
    for row in root.findChildren(StrengthRow):
        if row.isVisible():
            tight("装备名", row.item.name, "cell", row.name_room())
            tight("配方", row.recipe, "small", row.name_room())
    for row in root.findChildren(DataRow):  # 海克斯三个名字连着写，放不下可以省略，鼠标指着看全的
        if row.isVisible():
            for i, box in cells(row.width(), row.H):
                if i != AUGMENTS:
                    tight("表格里的字", row.texts[i], row.style(i)[0], box.width(), row.style(i)[1])
    for tag in root.findChildren(GroupLabel):
        if tag.isVisible():
            tight("组名", tag.title, "row-title", tag.W - 8)
            for line in tag.lines:
                tight("组名", line, "fig-meta", tag.W - 8)
    return out


def made_up_battle(ds):
    """编一局打完的：有人 C、有人坑、有人挂机，名字最长的英雄也在里面。"""
    from grandmaster.data.aram.post_game import Battle, Fighter

    dealer, front, helper = (3031, 3036, 3094), (3068, 3065, 3075), (6617, 3504, 6616)
    longest = max(ds.champions.values(), key=lambda c: len(c.name)).name
    rows = (  # 英雄、我方、杀死助、伤害、承伤、减免、治疗、控制、出装
        ("金克丝", True, (24, 7, 15), 61200, 24100, 11800, 5200, 21, dealer),
        ("赛恩", True, (9, 9, 28), 33800, 78100, 96400, 21900, 61, front),
        ("亚索", True, (11, 10, 15), 30900, 38200, 27100, 9800, 34, dealer),
        ("娜美", True, (2, 6, 38), 14100, 21900, 8800, 46200, 52, helper),
        (longest, True, (3, 12, 21), 19800, 29800, 12100, 3100, 44, dealer),
        ("艾克", False, (19, 8, 17), 58700, 47900, 41200, 30100, 30, dealer),
        ("蒙多医生", False, (8, 10, 22), 34200, 82300, 88700, 61900, 12, front),
        ("维迦", False, (11, 9, 20), 36900, 22700, 9100, 2400, 41, dealer),
        ("薇恩", False, (5, 14, 16), 25900, 27100, 11900, 7700, 6, dealer),
        ("凯南", False, (1, 8, 6), 6100, 14800, 7300, 900, 9, dealer))
    return Battle(1, True, tuple(
        Fighter(ds.champion_by_name(name).id, ally, name == "亚索", *kda, *numbers, items, penta=name == "艾克", away=name == "凯南")
        for name, ally, kda, *numbers, items in rows))


def made_up_swaps(bench, ds) -> None:
    """编一局大乱斗选人：替补席上有好几个英雄，点过几次，各种结果都有。"""
    from grandmaster.game.lcu import ChampSelectState, SwapReply
    from grandmaster.services.aram import bench as bt

    longest = max(ds.champions.values(), key=lambda c: len(c.name)).id  # 名字最长的也要放得下
    a, b, c, *others = (ds.champion_by_name(name).id for name in ("墨菲特", "亚索", "金克丝", "拉克丝", "锤石", "盖伦"))
    now, ok = time.monotonic(), SwapReply(True, 204)
    refused = SwapReply(True, 500, "Champion is on cooldown and cannot be swapped from the bench right now")
    bench.session = ChampSelectState(0, c, (), (a, longest, b, *others), True, 0)
    bench._seen = {a: now - 1.2, longest: now - 0.3, b: now - 60}
    bench.tries = [
        bt.Try(longest, "20:05:31", 2.8, now, 1, now, ok),
        bt.Try(c, "20:05:26", 2.6, now, 1, now, ok, bt.LANDED, 0.06),
        bt.Try(b, "20:05:22", 0.0, now, 1, now, ok, bt.LANDED, 0.05),
        bt.Try(a, "20:05:20", 0.0, now, 2, now, ok, bt.CANCELLED),
        bt.Try(longest, "20:05:12", 3.0, now, 20, now, refused, bt.TOO_LATE),
        bt.Try(b, "20:05:03", 3.0, now, 21, now, ok, bt.TOO_LATE),
        bt.Try(a, "20:04:51", 0.0, now, 9, now, ok, bt.GONE),
        bt.Try(a, "20:04:40", 0.0, now, 1, now, SwapReply(False, message="ConnectionError"), bt.OFFLINE)]


def made_up_reports(folder: Path) -> None:
    """编几个记下的问题：写了说明的、没写的、传过的。"""
    from grandmaster.data.feedback.reports import Report, Reports

    store = Reports(folder)
    for i, (where, note, sent) in enumerate((
            ("大乱斗游戏中", "第二张卡认成了别的，画面上是尖端发明家", 0.0), ("大乱斗选人中", "", 0.0),
            ("开着云顶", "桌宠走到商店上面以后不动了", 1.0))):
        name = f"20261226-19{30 - i * 7}00"
        store.path(name).mkdir(parents=True)
        store.put(Report(name, time.mktime(time.strptime(name, "%Y%m%d-%H%M%S")), where, note, sent))


def made_up_games(ds, n: int = 96) -> list:
    """编一份自己的战绩：常玩十几个英雄，每局四个海克斯，胜负随便给。"""
    import random

    from grandmaster.data.aram.my_games import MyGame

    dice = random.Random(7)
    heroes = sorted(ds.champions, key=lambda c: -ds.champions[c].games)[:18]
    longest = max(ds.augments.values(), key=lambda a: len(a.name)).id  # 名字最长的也要放得下
    pool = [longest, *dice.sample(sorted(ds.augments), 40)]
    return [MyGame(str(i), float(i), dice.choices(heroes, range(18, 0, -1))[0],
                   tuple(dict.fromkeys(dice.choices(pool, range(41, 0, -1), k=4))), dice.random() < 0.55)
            for i in range(1, n + 1)]


def made_up_players(ds) -> tuple[tuple, dict]:
    """编一局的队友和对手：各种情况都有，名字有长有短。"""
    import random

    from grandmaster.data.aram.players import Played
    from grandmaster.game.lcu import Seat
    from grandmaster.services.aram.players import DONE, FAILED, PRIVATE, READING, Found

    dice = random.Random(11)
    heroes = [max(ds.champions.values(), key=lambda c: len(c.name)).id, *dice.sample(sorted(ds.champions), 8)]
    names = ["今晚一定早睡", "雪人别冲了我害怕冲不动了", "小明", "嚎哭深渊老住户", "冰雪节摸鱼冠军", "上单教父", "路人甲", "", "丢雪球的"]
    states = [DONE, DONE, PRIVATE, DONE, DONE, DONE, FAILED, READING, DONE]
    seats, found = [], {}
    for i, (hero, name, state) in enumerate(zip(heroes, names, states)):
        games = tuple(Played(dice.choice((hero, *heroes)), dice.random() < 0.52, dice.randint(2, 28), dice.randint(3, 18),
                             dice.randint(8, 48), i != 3 and dice.random() < 0.8) for _ in range(20)) if state == DONE else ()
        found[f"p{i}"] = Found(state, name, games)
        seats.append(Seat(f"p{i}", hero, i < 4))
    seats[7] = Seat("", heroes[7], False, True)
    return tuple(seats), found


def made_up_tft(catalog, folder: Path, n: int = 6, comps=()):
    """编几局自己的云顶对局：名次、阵容、选过的海克斯，每个回合的金币、等级、血量，和伤害、羁绊这些。

    给了 comps（统计里的阵容）就照着它们上弈子，名字才对得上；最早的一局什么都没多记。
    """
    import random
    from collections import Counter

    from grandmaster.data.tft.details import Details, DetailStore, TraitUse
    from grandmaster.data.tft.journal import QUEUES, Game, Journal, Offer, Piece, Round, Track

    dice = random.Random(3)
    units = sorted((u for u in catalog.units.values() if 1 <= u.cost <= 5), key=lambda u: u.id)
    items = sorted(i for i, item in catalog.items.items() if item.icon)
    longest = sorted(catalog.augments, key=lambda a: -len(catalog.augments[a].name))  # 名字最长的也要放得下
    journal, details = Journal(folder / "tft-journal.json"), DetailStore(folder / "tft-details.json")
    now = 1_766_000_000.0
    for k in range(n):
        start, place = now - (k + 1) * 3000, 1 + k * 3 % 8
        team = [catalog.units[u.unit] for u in dice.choice(comps).comp.core] if comps and k % 4 else dice.sample(units, 9)
        pieces = tuple(Piece(u.id, dice.choice((1, 2, 2, 3)), tuple(dice.sample(items, dice.choice((0, 0, 1, 3)))))
                       for u in team)
        queue = dice.choice((1100, 1100, 1100, 1090, *QUEUES)) if comps else 1100
        journal.games.append(Game(f"编的{k}", start, start + 2200, queue, catalog.set_no or 0, place, dice.choice((7, 8, 9, 10)), pieces))
        for i, stage in enumerate(("2-1", "3-2", "4-2")):
            names = [*longest[i * 2:i * 2 + 2], dice.choice(longest)] if k == 0 else dice.sample(longest, 3)
            journal.offers.append(Offer(start + 300 * (i + 1), start + 300 * i + 330, catalog.set_no or 0, stage, tuple(names), (), names[i], i == 0))
        if k == n - 1:
            continue  # 有一局是没记每个回合的
        count = Counter(t for u in team for t in u.traits if t in catalog.traits)
        traits = [TraitUse(t, c, tier) for t, c in count.items() if (tier := sum(x.count <= c for x in catalog.traits[t].levels))]
        details.games[f"编的{k}"] = Details(dice.randint(20, 60) + (8 - place) * 18, max(0, 4 - place + dice.choice((0, 1))),
                                           dice.choice((0, 2, 7, 31, 64)), 45 - place * 2, 2200 - place * 90, "16.24", tuple(traits))
        rounds, gold, hp = [], 0, 100
        stages = [(1, b) for b in range(2, 5)] + [(a, b) for a in range(2, 8) for b in range(1, 8)]
        for i, (a, b) in enumerate(stages[:44 - place * 2]):
            gold += 5 + min(5, gold // 10) + dice.choice((0, 1, 3))
            level = min(9, 3 + (i + 4) // 5)
            spent = gold - dice.randint(0, 12) if (a, b) in ((3, 2), (4, 1), (4, 5)) or a > 4 else dice.choice((0, 0, 4, 8))
            hp -= dice.choice((0, 0, 3, 8)) + (a - 1) if a > 1 and dice.random() < 0.55 else 0
            hp = 0 if place > 1 and i == 43 - place * 2 else max(4, hp)  # 只有第一名最后还有血
            left = max(0, gold - spent)
            rounds.append(Round(f"{a}-{b}", left, gold, level, hp) if dice.random() > 0.05 else Round(f"{a}-{b}"))
            gold = left
        journal.tracks.append(Track(start + 60, start + 2100, tuple(rounds)))
    return journal, details


def overlay_shot(overlay, layout, window, path: Path) -> None:
    """游戏内的提示叠在几张空白卡片上，看位置合不合适。"""
    from PySide6.QtGui import QColor, QImage, QPainter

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
    img.copy(230, 0, 1460, 760).save(str(path))


def pet_shot(theme, path: Path) -> None:
    """桌宠的每个样子各画一只：换了图以后看看缺哪张、歪没歪。"""
    from PySide6.QtGui import QColor, QImage, QPainter

    from grandmaster.ui.ingame.tft.pet import Bubble, PetWindow, Pose
    from grandmaster.ui.ingame.tft.pet_art import Art

    pet, bubble = PetWindow(Art()), Bubble(theme.hud())
    pet.set_cell(pet.art.cell(1.0))
    walk = pet.art.walk or ("stand",)
    rows = ([Pose("stand"), *(Pose(name) for name in walk), *(Pose(name, left=True) for name in walk)],
            [*(Pose(mood) for mood in ("blink", "happy", "hurt", "wow")), Pose(sunk=0.4), Pose(sunk=0.8), Pose(faint=True)],
            [*(Pose(gold=n * 10) for n in range(1, 6)), Pose(hp=40), Pose(hp=20)])
    w, h = pet.width() + 12, pet.height() + 12
    img = QImage(w * max(map(len, rows)), h * len(rows) + 90, QImage.Format_RGB32)
    img.fill(QColor("#35506B"))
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
    img.save(str(path))


def show_latest_version() -> None:
    """从源码运行没有版本号，截图上写最近发布的那个。"""
    from grandmaster import version

    done = subprocess.run(["git", "tag", "--list", "v*", "--sort=-v:refname"], cwd=Path(__file__).parent, capture_output=True, text=True)
    if tags := done.stdout.split():
        version.app_version = lambda: tags[0][1:]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("data", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--icons", type=Path)
    ap.add_argument("--tft", type=Path)
    ap.add_argument("--width", type=int, default=1180)
    ap.add_argument("--height", type=int, default=800)
    ap.add_argument("--full", action="store_true", help="每页另存一张不截断的长图")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    show_latest_version()  # 要在引入界面之前

    from PySide6.QtCore import QRect
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtWidgets import QApplication

    from grandmaster.config import Settings
    from grandmaster.data.tft.journal import Journal
    from grandmaster.engine.aram import build_advice
    from grandmaster.engine.aram.post_game import review
    from grandmaster.game.lcu import ChampSelectState
    from grandmaster.game.live import LiveState
    from grandmaster.geometry import Box, Rect
    from grandmaster.services import feedback
    from grandmaster.services.controller import Controller
    from grandmaster.services.models import ClientSnapshot
    from grandmaster.services.quick_chat import NOT_ADMIN
    from grandmaster.system.windows import WindowInfo
    from grandmaster.ui import window as mw
    from grandmaster.ui.icons import IconCache
    from grandmaster.ui.ingame.feedback import FeedbackHud
    from grandmaster.ui.ingame.hud import HudManager
    from grandmaster.ui.ingame.overlay import AugmentOverlay
    from grandmaster.ui.theme import Theme
    from grandmaster.vision.aram.cards import standard_layouts
    from grandmaster.vision.matcher import DetectedCard

    IconCache._request = lambda self, url: None  # 不联网
    app = QApplication([])
    tmp = Path(tempfile.mkdtemp())
    mw.app_data_dir = feedback.app_data_dir = feedback.app_config_dir = lambda: tmp
    made_up_reports(tmp / "feedback")
    mw.bundled_icons_dir = lambda: args.icons
    if args.tft:
        shutil.copytree(args.tft, tmp / "d" / "tft")

    def settle(sec: float = 0.05) -> None:
        end = time.time() + sec
        while time.time() < end:
            app.processEvents()
        for _ in range(3):  # 换过内容后要排几轮才排得好，机器慢时也要等它排完再截图
            app.processEvents()

    problems: list[str] = []
    for mode in ("dark", "light"):
        s = Settings(data_dir=str(tmp / "d"), auto_update_data=False, auto_update_app=False, ocr_backend="none",
                     appearance=mode)
        s.save = lambda *a, **k: None
        theme = Theme.create(s.accent, mode)
        theme.apply(app)
        c = Controller(s)
        overlay = AugmentOverlay(theme=theme)
        w = mw.MainWindow(c, overlay, theme)
        c.data.load(data_dir_of(args.data))
        end = time.time() + 15
        while c.data.band_gaps is None and time.time() < end:
            settle(0.02)
        ds = c.dataset

        def cid(name: str, ds=ds) -> int:
            return ds.champion_by_name(name).id

        def shot(name: str, page: int, w=w, mode=mode) -> None:
            w.show_page(page)
            settle()
            w.grab().save(str(args.out / f"{mode}-{name}.png"))
            if mode == "dark":
                problems.extend(cramped(w, theme, name))
            if args.full:
                w.stack.widget(page).widget().grab().save(str(args.out / f"{mode}-{name}-full.png"))

        w.resize(args.width, args.height)
        w.show()
        shot("1-heroes", 0)
        shot("2-augments-empty", 1)
        # 选人
        cs = ChampSelectState(0, cid("盖伦"), (cid("金克丝"), cid("拉克丝"), cid("锤石")),
                              (cid("墨菲特"), cid("亚索")), True, 1)
        c.game.apply(ClientSnapshot(lcu_connected=True, phase="ChampSelect", queue_id=2400, champ_select=cs))
        shot("3-champ-select", 0)
        hud = HudManager(c, theme, w.icons, window_finder=lambda _c: WindowInfo(Rect(0, 0, 1600, 900), True))
        hud.champ.set_advice(c.data.advisor.advise(cs.my_champion_id, cs.bench_champion_ids, cs.teammate_champion_ids,
                                              rerolls_remaining=1))
        # 游戏中
        live = LiveState("KIWI", 600.0, "盖伦", "", 11, (), False, ("拉克丝", "安妮", "辛德拉", "金克丝", "墨菲特"))
        c.game.apply(ClientSnapshot(lcu_connected=True, phase="InProgress", queue_id=2400, live=live))
        c.set_champion(cid("盖伦"))
        ids = [ds.augment_by_name(n).id for n in ("装甲冲击", "高压锅", "尖端发明家")]
        window = Rect(0, 0, 1920, 1080)
        layouts = {lay.count: lay for lay in standard_layouts(window)}

        def offer(ids: list[int], missing: int = 0, c=c, layouts=layouts, window=window) -> None:
            lay = layouts[len(ids) + missing]
            c.handle_cards([DetectedCard(a, "", 100, Box(lay.name(window, k).left, 429, 260, 32), "", lay.card(window, k))
                            for k, a in enumerate(ids)], window, missing)

        four = [*ids, ds.augment_by_name("水果化").id]  # 四选一，稀有度混着
        offer(four)
        shot("4-augments-four", 1)
        if mode == "dark":
            overlay_shot(overlay, layouts[4], window, args.out / "hud-overlay-four.png")
        c.scan.cardsChanging.emit(tuple(four[:2] + four[3:]))
        shot("4-augments-waiting", 1)
        if mode == "dark":
            overlay_shot(overlay, layouts[4], window, args.out / "hud-overlay-waiting.png")
        offer(ids[:2], 1)
        shot("4-augments-missing", 1)
        c.history.clear()
        c._mixed_rarity = False
        offer(ids)
        c.mark_owned(ids[0])
        w.augments.refresh_owned()
        shot("4-augments", 1)
        shot("5-build", 2)
        w.players.toggle.setChecked(False)
        shot("5-players-off", mw.PLAYERS)
        w.players.toggle.setChecked(True)
        shot("5-players-waiting", mw.PLAYERS)
        seats, c.players._found = made_up_players(ds)
        c.players.seats = seats[:4]
        c.players.changed.emit()
        shot("5-players-select", mw.PLAYERS)
        c.players.seats = seats
        c.players.changed.emit()
        shot("5-players", mw.PLAYERS)
        shot("5-post-game-empty", mw.POST_GAME)
        c.post_game.state, c.post_game.review = "done", review(made_up_battle(ds), ds.items)
        c.post_game.changed.emit()
        shot("5-post-game", mw.POST_GAME)
        shot("5-record-empty", mw.RECORD)
        c.record.store.games = made_up_games(ds)
        c.record.changed.emit()
        shot("5-record", mw.RECORD)
        shot("5-bench-waiting", mw.BENCH)
        made_up_swaps(c.bench, ds)
        c.bench.changed.emit()
        shot("5-bench", mw.BENCH)
        w.settings_page.quick_chat.toggle.setChecked(True)
        w.settings_page.show_group("common")
        shot("6-settings-chat", mw.SETTINGS)
        w.settings_page.quick_chat.toggle.setChecked(False)
        for key in w.settings_page.groups:
            w.settings_page.show_group(key)
            shot(f"6-settings-{key}", mw.SETTINGS)
        if args.tft:
            w.set_game_mode("tft")
            end = time.time() + 15
            while c.tft.stats is None and time.time() < end:
                settle(0.02)
            shot("7-tft-comps", mw.TFT_COMPS)
            w.tft_comps.entries[0].toggle()
            shot("7-tft-comps-open", mw.TFT_COMPS)
            w.tft_comps.entries[0].toggle()
            next(e for e in w.tft_comps.entries if len(e.rating.comp.flex) > 2).toggle()
            shot("7-tft-comps-flex", mw.TFT_COMPS)
            w.tft_comps.search.setText("阿狸")
            shot("7-tft-comps-search", mw.TFT_COMPS)
            w.tft_comps.search.setText("")
            c.tft.set_rank("chal")
            shot("7-tft-comps-rank", mw.TFT_COMPS)
            c.tft.set_rank("master")
            shot("8-tft-units", mw.TFT_UNITS)
            w.tft_units.open_unit(c.tft.catalog.units_named("阿狸")[0].id)
            shot("8-tft-unit", mw.TFT_UNITS)
            shot("9-tft-items", mw.TFT_ITEMS)
            w.tft_items.show_kind("artifact")
            shot("9-tft-artifacts", mw.TFT_ITEMS)
            w.tft_items.search.setText("反曲之弓")
            shot("9-tft-items-search", mw.TFT_ITEMS)
            shot("9-tft-augments", mw.TFT_AUGMENTS)
            w.tft_augments.search.setText("金币")
            shot("9-tft-augments-search", mw.TFT_AUGMENTS)
            c.journal.journal = Journal(tmp / "没有的.json")
            c.journal.changed.emit()
            shot("9-tft-games-empty", mw.TFT_GAMES)
            shot("9-tft-data-empty", mw.TFT_DATA)
            c.journal.journal, c.journal.details = made_up_tft(c.tft.catalog, tmp)
            c.journal.changed.emit()
            shot("9-tft-games", mw.TFT_GAMES)
            c.journal.journal, c.journal.details = made_up_tft(c.tft.catalog, tmp, 60, c.tft.ratings)
            c.journal.changed.emit()
            shot("9-tft-data", mw.TFT_DATA)
            w.tft_data.head.buttons[2].click()  # 按名次排
            w.tft_data.tabs.buttons["ranked"].click()
            shot("9-tft-data-place", mw.TFT_DATA)
            w.tft_data.tabs.buttons["other"].click()
            shot("9-tft-data-other", mw.TFT_DATA)
            w.tft_data.tabs.buttons["all"].click()
            w.tft_data.rows[0].clicked.emit()
            shot("9-tft-data-game", mw.TFT_GAMES)
            w.set_game_mode("aram")

        if mode == "light":  # 游戏内的提示始终是深色，只出一份；在浅色外观下出，字的颜色跟错了看得出来
            hud.build.set_advice(build_advice(ds, cid("盖伦"), (ids[0],), (3046,), c.data.model, enemy_ids=c.enemy_ids()), "盖伦")
            overlay_shot(overlay, layouts[3], window, args.out / "hud-overlay.png")
            pet_shot(theme, args.out / "hud-pet.png")
            note = FeedbackHud(c.feedback, theme)
            note.said.setText("记下来了")
            hud.timer.stop()  # 不然隔一会儿又按游戏里的状态改回去
            hud.chat.open_menu(["长" * 40, *c.chat.lines[1:]], QRect(0, 0, 1600, 900))
            hud.chat.phrases.mark(2)
            mates = hud.champ.mates.lines
            for name, panel in (("hud-champ", hud.champ), ("hud-champ-mates", hud.champ),
                                ("hud-build", hud.build), ("hud-build-start", hud.build),
                                ("hud-loading-left", hud.loading[0]), ("hud-loading-right", hud.loading[1]),
                                ("hud-loading-narrow", hud.loading[1]), ("hud-post-game", hud.post_game),
                                ("hud-chat", hud.chat), ("hud-chat-note", hud.chat), ("hud-feedback", note)):
                if name.startswith("hud-champ"):  # 没打开「查战绩」和打开了的
                    hud.champ.set_mates(mates if name.endswith("mates") else [])
                if name == "hud-chat-note":
                    hud.chat.show_note(NOT_ADMIN, QRect(0, 0, 1600, 900), None)
                if name.startswith("hud-loading"):  # 最宽的样子，和小窗口里最窄的样子
                    panel.WIDTH = 200 if name.endswith("narrow") else 300
                    panel.setFixedWidth(panel.WIDTH)
                if name == "hud-build-start":
                    hud.build.set_first(["考尔菲德的战锤", "荧尘"])
                panel.resize(panel.fitted())
                panel.show()
                settle()
                problems.extend(cramped(panel, theme, name))
                size = panel.size()
                img = QImage(size.width() + 40, size.height() + 40, QImage.Format_RGB32)
                img.fill(QColor("#35506B"))
                p = QPainter(img)
                p.drawPixmap(20, 20, panel.grab())
                p.end()
                img.save(str(args.out / f"{name}.png"))
        hud.close()
        c.shutdown()
        w.close()
        w.deleteLater()
        settle()
    print(f"字体：{theme.fonts.sans}、{theme.fonts.mono}，中文 {theme.fonts.chinese}")
    print(f"放不下的文字：{len(problems)} 处")
    for line in problems:
        print(f"  {line}")
    print(f"已保存到 {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
