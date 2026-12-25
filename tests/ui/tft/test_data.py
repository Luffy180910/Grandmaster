"""云顶的「数据」页：一局一行，点列名排序，按模式筛选，点一局去看细的，导出。"""

import csv

import pytest

pytest.importorskip("PySide6")

from grandmaster.data.tft.details import parse_details  # noqa: E402
from grandmaster.data.tft.journal import Offer, Round, Track, parse_history  # noqa: E402
from tests.data.tft.history_raw import game, payload  # noqa: E402
from tests.ui.tft.test_games import window  # noqa: E402,F401
from tests.ui.tft.test_pages import open_tft, tags  # noqa: E402
from tests.ui.tft.test_pages import window as plain_window  # noqa: E402,F401

QUEUES = (1100, 1100, 1090, 1160)


def fill(w, n=4, known=3):
    """n 局，只有新的 known 局有伤害、羁绊这些；最早一局记了海克斯和回合。"""
    games = [game(f"G{i}", 1_000_000 + i * 4000, 1 + i * 3 % 8, QUEUES[i % 4], total_damage_to_players=100 - i) for i in range(n)]
    j, raw = w.c.journal, payload(*games)
    j.journal.add_games(parse_history(raw, "me"))
    j.details.put({gid: d for gid, d in parse_details(raw, "me").items() if int(gid[1:]) >= n - known}, {f"G{i}" for i in range(n)})
    a, b = list(w.c.tft.catalog.augments)[:2]
    j.journal.put_offer(Offer(999_000.0, 999_010.0, 19, "2-1", (a, b, ""), (), b))
    j.journal.put_track(Track(998_100.0, 999_940.0, (Round("2-1", 10, 14, 4, 100), Round("2-2", 3, 20, 5, 91))))
    j.changed.emit()
    return b


def open_data(w):
    open_tft(w)
    w.sidebar.nav_buttons[13].click()
    return w.tft_data


def listed(page):
    return [r.row.game.id for r in page.rows]


def column(page, caption):
    """每一行这一列写了什么。"""
    from grandmaster.ui.widgets.tft.data import FIELDS

    i = next(i for i, f in enumerate(FIELDS) if f.column.caption == caption)
    return [r.texts[i] for r in page.rows]


def head(page, caption):
    return next(b for b in page.head.buttons if b.text() == caption)


def test_says_what_to_do_when_empty(window):
    page = open_data(window)
    assert page.verdict.text() == "还没有对局记录" and "登录云顶客户端" in page.verdict.sub.text()  # 默认开着
    assert not page.blank.isHidden() and "不会存" in page.blank.text.text() and page.rows == []
    assert all(w.isHidden() for w in (page.head, page.tabs, page.btn_export, page.btn_more, page.btn_folder))
    window.c.journal.set_enabled(False)
    assert "打开「记录我的云顶对局」" in page.verdict.sub.text()


def test_one_game_a_row(window):
    page = open_data(window)
    augment = fill(window)
    assert listed(page) == ["G3", "G2", "G1", "G0"] and page.blank.isHidden()  # 新的在前
    assert page.verdict.text() == "3 局平均第 4.00 名" and "另有 1 局是别的模式" in page.verdict.sub.text()
    assert column(page, "名次") == ["2", "7", "4", "1"] and column(page, "模式") == ["双人作战", "匹配", "排位", "排位"]
    assert column(page, "阵容") == ["K/DA 阿狸"] * 4 and column(page, "打到") == ["6-4", "6-4", "6-4", "–"]
    assert column(page, "伤害") == ["97", "98", "99", "–"]  # 以前没记过的画短横，不写 0
    assert column(page, "海克斯") == ["–", "–", "–", window.c.tft.catalog.augments[augment].name]
    window.grab()


def test_click_a_column_to_sort(window):
    page = open_data(window)
    fill(window)
    head(page, "名次").click()
    assert listed(page) == ["G0", "G3", "G1", "G2"] and "从小到大" in head(page, "名次").accessibleName()  # 第一名在最上面
    head(page, "名次").click()
    assert listed(page) == ["G2", "G1", "G3", "G0"]
    head(page, "伤害").click()
    assert listed(page) == ["G1", "G2", "G3", "G0"]  # 没有数的在最后
    head(page, "伤害").click()
    assert listed(page) == ["G3", "G2", "G1", "G0"]
    assert "正在" not in head(page, "名次").accessibleName() and not head(page, "海克斯").isEnabled()
    window.c.journal.changed.emit()  # 后台多读到了东西：还是这个顺序
    assert listed(page) == ["G3", "G2", "G1", "G0"] and page.head.key == "damage"


def test_filter_by_mode(window):
    page = open_data(window)
    fill(window)
    page.tabs.buttons["ranked"].click()
    assert listed(page) == ["G1", "G0"] and page.verdict.text() == "2 局平均第 2.50 名"
    page.tabs.buttons["other"].click()
    assert listed(page) == ["G3"] and page.verdict.text() == "1 局其他模式" and "不算平均" in page.verdict.sub.text()
    window.c.journal.journal.games = [g for g in window.c.journal.journal.games if g.queue != 1160]
    window.c.journal.changed.emit()
    assert page.rows == [] and page.verdict.text() == "没有其他模式的对局" and not page.btn_export.isEnabled()
    page.tabs.buttons["all"].click()
    assert len(page.rows) == 3 and page.btn_export.isEnabled()


def test_long_tables_open_in_parts(window):
    page = open_data(window)
    fill(window, 120, 120)
    assert len(page.rows) == 50 and not page.btn_more.isHidden()
    page.btn_more.click()
    page.btn_more.click()
    assert len(page.rows) == 120 and page.btn_more.isHidden()
    head(page, "名次").click()
    assert len(page.rows) == 50  # 换了顺序，从头看起


def test_narrow_windows_drop_the_less_important_columns(window):
    from grandmaster.ui.widgets.tft.data import FIELDS, cells

    page = open_data(window)
    fill(window)
    shown = lambda width: [FIELDS[i].column.caption for i, _ in cells(width, 38)]  # noqa: E731
    assert len(shown(890)) == len(FIELDS) and [f.column.caption for f in FIELDS if f.column.caption not in shown(790)] == ["模式", "淘汰", "剩金币"]
    page.head.resize(790, page.head.H)
    page.head.resizeEvent(None)  # 窗口没显示出来时，Qt 不会自己叫
    assert [b.text() for b in page.head.buttons if not b.isHidden()] == shown(790)
    for width in (790, 890, 1008):  # 每一列都不重叠，海克斯那一列放得下两三个名字
        boxes = [box for _, box in cells(width, 38)]
        assert all(a.right() <= b.left() for a, b in zip(boxes, boxes[1:])) and boxes[-1].right() == width
        assert dict(cells(width, 38))[5].width() > 180


def test_tooltips_have_the_rest(window):
    from grandmaster.ui.widgets.tft.data import AUGMENTS, COMP, ROUND

    page = open_data(window)
    augment = fill(window)
    newest, oldest = page.rows[0], page.rows[-1]
    assert newest.tip(COMP).split("\n") == ["K/DA 阿狸", "羁绊：K/DA 3", "阿狸 2 星：无尽之刃", "萨勒芬妮 3 星"]
    assert newest.tip(ROUND) == "活了 33 分钟" and newest.tip(AUGMENTS) == "" and newest.tip(-1) == "" and oldest.tip(ROUND) == ""
    name = window.c.tft.catalog.augments[augment].name
    assert oldest.tip(AUGMENTS).startswith(f"2-1：{name}（猜的）\n") and "给过：" in oldest.tip(AUGMENTS)


def test_open_a_game_and_come_back(window):
    """点一局去「对局」页只看它；从那里回来，表格还是刚才的样子。"""
    from grandmaster.ui.modes import TFT_DATA, TFT_GAMES

    w = window
    page, games = open_data(w), w.tft_games
    fill(w)
    head(page, "名次").click()
    page.rows[0].clicked.emit()
    assert w.stack.currentIndex() == TFT_GAMES and [c.review.game.id for c in games.cards] == ["G0"]
    assert games.verdict.text() == "第 1 名，K/DA 阿狸" and "造成" not in games.verdict.sub.text()  # 没记到的不写
    assert not games.cards[0].chart.isHidden() and [t[0] for t in tags(games)] == ["这一局"]
    assert games.toggle.isHidden() and games.btn_clear.isHidden() and not games.btn_back.isHidden()
    w.grab()
    (line,) = games.cards[0].offers  # 在这里改了选的哪张，还是只看这一局，表格也跟着变
    line.buttons[0].click()
    first = w.c.tft.catalog.augments[next(iter(w.c.tft.catalog.augments))].name
    assert len(games.cards) == 1 and column(page, "海克斯")[0] == first
    games.btn_back.click()
    assert w.stack.currentIndex() == TFT_DATA and listed(page) == ["G0", "G3", "G1", "G2"]
    page.rows[1].clicked.emit()
    assert "造成 97 点伤害，淘汰 2 人，剩 4 金币" in games.verdict.sub.text() and "羁绊：K/DA 3" in games.verdict.sub.text()
    w.sidebar.nav_buttons[TFT_GAMES].click()  # 自己点「对局」是要看全部
    assert len(games.cards) == 4 and games.btn_back.isHidden() and not games.toggle.isHidden()


def test_cleared_while_looking_at_one_game(window):
    w = window
    page = open_data(w)
    fill(w)
    page.rows[0].clicked.emit()
    w.c.journal.clear()
    assert w.tft_games.cards == [] and w.tft_games.btn_back.isHidden() and not w.tft_games.toggle.isHidden()
    assert page.rows == [] and page.verdict.text() == "还没有对局记录"


# ---------------------------------------------------------------------- 导出
def test_export_everything_that_matches(window, tmp_path, monkeypatch):
    """导出的是选着的模式的全部对局，不只是列出来的几十局。"""
    from grandmaster.ui.pages.tft import data

    page = open_data(window)
    fill(window, 120, 120)
    path, opened = tmp_path / "导出" / "对局.csv", []
    path.parent.mkdir()
    monkeypatch.setattr(page, "ask_path", lambda: path)
    monkeypatch.setattr(data.QDesktopServices, "openUrl", lambda url: opened.append(url.toLocalFile()))
    page.btn_export.click()
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 120 and rows[0]["对局编号"] == "G119" and rows[-1]["2-1 海克斯"] and (tmp_path / "导出" / "对局-每回合.csv").exists()
    assert page.said.text() == "导出了 120 局，两个文件" and not page.btn_folder.isHidden()
    page.btn_folder.click()
    assert [str(tmp_path / "导出")] == [str(type(tmp_path)(p)) for p in opened]
    page.tabs.buttons["normal"].click()
    page.btn_export.click()
    assert page.said.text() == "导出了 30 局匹配，两个文件"


def test_export_cancelled_or_failed(window, tmp_path, monkeypatch):
    page = open_data(window)
    fill(window)
    monkeypatch.setattr(page, "ask_path", lambda: None)
    page.btn_export.click()
    assert page.said.text() == ""
    monkeypatch.setattr(page, "ask_path", lambda: tmp_path / "没有这个文件夹" / "对局.csv")
    page.btn_export.click()
    assert "没有导出" in page.said.text() and page.btn_folder.isHidden()


def test_never_replaces_a_file_nobody_asked_about(window, tmp_path, monkeypatch):
    """同名的第一个文件，系统会问要不要替换；第二个没人问过，不能悄悄换掉。"""
    page = open_data(window)
    fill(window)
    path, rounds = tmp_path / "对局.csv", tmp_path / "对局-每回合.csv"
    rounds.write_text("写了批注的", encoding="utf-8")
    monkeypatch.setattr(page, "ask_path", lambda: path)
    page.btn_export.click()
    assert "换个名字" in page.said.text() and rounds.read_text(encoding="utf-8") == "写了批注的" and not path.exists()
    path.write_text("", encoding="utf-8")  # 两个都在：替换第一个时答应过了
    page.btn_export.click()
    assert "两个文件" in page.said.text() and "写了批注的" not in rounds.read_text(encoding="utf-8-sig")


def test_ask_path_adds_the_suffix(window, tmp_path, monkeypatch):
    """自己写的文件名没带 .csv 时补上，不然 Excel 双击打不开。"""
    from PySide6.QtWidgets import QFileDialog

    page = open_data(window)
    page.folder = tmp_path
    names = []

    def accept(dialog):
        names.append(dialog.selectedFiles()[0])
        dialog.selectFile("我的对局")
        return True

    monkeypatch.setattr(QFileDialog, "exec", accept)
    assert page.ask_path() == tmp_path / "我的对局.csv" and names[0].endswith(".csv") and "云顶对局 20" in names[0]
    monkeypatch.setattr(QFileDialog, "exec", lambda dialog: False)
    assert page.ask_path() is None
