"""战绩页：没有记录时说明怎么来的，有了就列出自己的英雄和海克斯，清空要点两次。"""

import pytest

pytest.importorskip("PySide6")

from grandmaster.data.aram.my_games import MyGame, MyGames  # noqa: E402
from grandmaster.services.models import ClientSnapshot  # noqa: E402
from grandmaster.ui.modes import RECORD  # noqa: E402


@pytest.fixture()
def window(qapp, mini_dir, tmp_path, monkeypatch):
    from grandmaster.config import Settings
    from grandmaster.services.controller import Controller
    from grandmaster.ui import window as mw

    monkeypatch.setattr(mw, "app_data_dir", lambda: tmp_path / "app")
    settings = Settings(data_dir=str(tmp_path / "data"), auto_update_data=False, auto_update_app=False, ocr_backend="none")
    settings.save = lambda *a, **k: None
    c = Controller(settings)
    c.record.store = MyGames(tmp_path / "record.json")
    w = mw.MainWindow(c)
    c.data.load(mini_dir)
    yield w
    c.shutdown()
    w.close()


def game(gid: int, champion: int = 1, augments=(101,), win: bool = True) -> MyGame:
    return MyGame(str(gid), float(gid), champion, tuple(augments), win)


def fill(w, games) -> None:
    w.c.record.store.add(games, max(g.at for g in games))
    w.c.record.changed.emit()


def listed(column) -> list[tuple[str, int, int]]:
    return [(x.name, x.tally.games, x.tally.wins) for x in column.list.lines]


def test_explains_itself_when_empty(window):
    page = window.record
    window.sidebar.nav_buttons[RECORD].click()
    assert window.stack.currentIndex() == RECORD and window.champion_bar.isHidden()
    assert page.verdict.text() == "还没有海斗对局记录" and "自动记录" in page.blank.text.text()
    assert page.columns.isHidden() and page.btn_clear.isHidden() and page.note.isHidden()
    assert "没连上" in page.state.text() and page.btn_reload.isHidden()
    window.c.game.apply(ClientSnapshot(lcu_connected=True, phase="None"))
    assert not page.btn_reload.isHidden() and "自动记" in page.state.text()


def test_lists_my_champions_and_augments(window):
    page = window.record
    window.show_page(RECORD)
    fill(window, [game(1, 1, (101, 201)), game(2, 1, (101,), False), game(3, 2, (101, 7777)), game(4, 1, (301,))])
    assert page.verdict.text() == "4 局，胜率 75%"
    assert "3 胜 1 负" in page.verdict.sub.text() and "靠运气就能上下差 49%" in page.verdict.sub.text()
    assert listed(page.heroes) == [("强英雄", 3, 2), ("弱英雄", 1, 1)]
    assert listed(page.augments) == [("金色甲", 3, 2), ("棱彩之心", 1, 1), ("白银之刃", 1, 1)]  # 资料里没有的不列
    assert [x.rarity for x in page.augments.list.lines] == ["gold", "prismatic", "silver"]
    tips = [x.tip for x in (page.heroes.list.lines[0], page.augments.list.lines[0])]
    assert "2 胜 1 负" in tips[0] and "用这个英雄，大家的胜率是 59." in tips[0] and "用同样的英雄拿它，大家的胜率是" in tips[1]
    assert not page.columns.isHidden() and not page.note.isHidden()
    window.grab()


def test_long_lists_show_the_most_played_first(window, monkeypatch):
    page = window.record
    names = {i: type("A", (), {"id": i, "name": f"海克斯{i}", "rarity": "gold", "text": ""})() for i in range(500, 520)}
    monkeypatch.setattr(window.c.dataset, "augments", names)
    fill(window, [game(k, 1, range(500, 500 + k)) for k in range(1, 21)])
    column = page.augments
    assert len(column.list.lines) == 12 and column.list.lines[0].name == "海克斯500"
    assert column.btn_all.text() == "显示全部 20 个" and not column.btn_all.isHidden() and page.heroes.btn_all.isHidden()
    column.btn_all.click()
    assert len(column.list.lines) == 20 and "只看" in column.btn_all.text()
    fill(window, [game(30, 2)])  # 又打完一局：展开的还是展开的
    assert len(column.list.lines) == 20
    column.btn_all.click()
    assert len(column.list.lines) == 12
    window.grab()


def test_clearing_needs_two_clicks(window):
    page = window.record
    fill(window, [game(1)])
    page.btn_clear.click()
    assert window.c.record.games and "再点一次" in page.btn_clear.text()
    page.refresh()  # 中间刷新过，要重新确认
    page.btn_clear.click()
    assert window.c.record.games
    page.btn_clear.click()
    assert window.c.record.games == [] and page.verdict.text() == "还没有海斗对局记录" and page.columns.isHidden()


def test_reload_reads_everything_again(window, monkeypatch):
    asked = []
    monkeypatch.setattr(window.c.record, "read", lambda everything=False: asked.append(everything))
    window.record.btn_reload.click()
    assert asked == [True]


def test_record_opens_before_the_statistics_are_ready(qapp, tmp_path, monkeypatch):
    """统计数据还没读进来时也能看总胜率，不报错。"""
    from grandmaster.config import Settings
    from grandmaster.services.controller import Controller
    from grandmaster.ui import window as mw

    monkeypatch.setattr(mw, "app_data_dir", lambda: tmp_path / "app")
    settings = Settings(data_dir=str(tmp_path / "data"), auto_update_data=False, auto_update_app=False, ocr_backend="none")
    settings.save = lambda *a, **k: None
    c = Controller(settings)
    c.record.store = MyGames(tmp_path / "record.json")
    c.record.store.add([game(1)], 1.0)
    w = mw.MainWindow(c)
    try:
        w.show_page(RECORD)
        assert w.record.verdict.text() == "1 局，胜率 100%" and "大家" not in w.record.verdict.sub.text()
        w.grab()
    finally:
        c.shutdown()
        w.close()
