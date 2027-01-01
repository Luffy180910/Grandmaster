"""主窗口（无窗口模式）。没有安装 PySide6 时跳过。"""

import pytest

pytest.importorskip("PySide6")

from grandmaster.game.lcu import ChampSelectState
from grandmaster.geometry import Box, Rect
from grandmaster.services.models import ClientSnapshot
from grandmaster.vision.matcher import DetectedCard
from tests.helpers import wait_for

GAME = Rect(0, 0, 1600, 900)


def three_cards(*ids):
    """屏幕上并排的几张卡。"""
    return [DetectedCard(a, "", 100, Box(100 + i * 400, 300, 150, 30), "") for i, a in enumerate(ids)]


def test_main_window_flow(qapp, window, ingame, mini_dir, tmp_path):
    w, c, theme, overlay = window, window.c, window.theme, ingame.aram.overlay
    c.data.load(mini_dir)
    assert w.champion_bar.combo.count() == 3
    assert w.windowTitle() == "Luffy 的 Grandmaster"
    assert w.sidebar.nick_label.text() == "Luffy"
    assert w.sidebar.motto_label.text() == "lpl救世主-✌️神"
    assert w.sidebar.avatar.image_path == ""  # 默认自带的像素小人头像
    assert overlay._avatar == ""

    # 选人阶段：当前弱英雄，替补席有强英雄（冷门英雄留在池子里，用来算掷骰子期望）
    cs = ChampSelectState(2, (), (1,), True, 1)
    c.game.apply(ClientSnapshot(lcu_connected=True, phase="ChampSelect", queue_id=2400, champ_select=cs))
    assert "强英雄" in w.heroes.verdict.text()
    assert len(w.heroes.bars.options) == 2
    assert "掷一次骰子" in w.heroes.reroll.text() and "E[" not in w.heroes.reroll.text()
    assert not w.heroes.select_box.isHidden()
    assert c.coach.champion_id == 2 and w.champion_bar.header.name.text() == "弱英雄"
    assert "选人中" in w.sidebar.st_lcu.text.text()

    # 进入游戏，识别到三张卡
    c.game.apply(ClientSnapshot(lcu_connected=True, phase="InProgress", queue_id=2400))
    c.coach.handle_cards(three_cards(102, 101, 103), GAME)
    assert "金色甲" in w.augments.verdict.text()
    assert len(w.augments.visible_cards()) == 3
    assert w.augments.history_box.count() == 1
    assert overlay.isVisible()
    w.grab()  # 触发一次绘制，确保自绘控件不报错
    overlay.grab()

    # 在卡片上标记已拿、出装联动
    w.augments.cards[1].btn_owned.click()
    assert c.coach.owned_augments == [101]
    assert w.augments.owned_box.count() == 2  # 提示文字 + 一个已拿标签

    # 手动模拟
    w.augments.sim_input.setText("金色乙，金色丙")
    w.augments.simulate()
    assert len(w.augments.visible_cards()) == 2

    # 出装页
    c.coach.set_champion(1)
    assert w.builds.route_count == 2 and w.champion_bar.header.name.text() == "强英雄"

    # QQ 粉丝群
    assert w.settings_page.profile.fan_group_label.text() == "1012710508"
    w.settings_page.profile.btn_copy_group.click()
    assert qapp.clipboard().text() == "1012710508"
    assert w.settings_page.profile.btn_copy_group.text() == "已复制"

    # 个人设置：昵称、主题色
    w.settings_page.profile.ed_nick.setText("测试玩家")
    w.settings_page.profile.set_profile("nickname", w.settings_page.profile.ed_nick.text())
    assert w.windowTitle() == "测试玩家 的 Grandmaster"
    from PySide6.QtGui import QImage
    pic = tmp_path / "me.jpg"
    img = QImage(32, 32, QImage.Format_RGB32)
    img.fill(0xFF8800)
    img.save(str(pic))
    w.settings_page.profile.set_profile("avatar_path", str(pic))
    assert w.sidebar.avatar.image_path == str(pic) and overlay._avatar == str(pic)
    w.settings_page.profile.set_profile("avatar_path", "monogram")
    assert w.sidebar.avatar.image_path == "monogram"
    w.settings_page.profile.set_profile("avatar_path", "")
    assert w.sidebar.avatar.image_path == ""
    w.settings_page.look.set_accent("#D4A35E")
    assert theme.accent_setting == "#D4A35E" and theme.color("accent") == theme.swatch("#D4A35E")
    assert overlay.theme.color("accent").name() == "#d4a35e"  # 游戏画面上的始终是深色外观的那个
    for page in w.pages["aram"][:4]:
        w.show_page(page)
        w.grab()

    # 游戏结束清除悬浮窗
    c.game.apply(ClientSnapshot(lcu_connected=True, phase="EndOfGame"))
    assert not overlay.isVisible()


def test_band_gap_shown_on_cards_table_and_overlay(window, ingame, mini_dir):
    """分段对比后台算好后，卡片、排行表和游戏内提示都显示「娱乐局用得更好」。"""
    c, page, overlay = window.c, window.augments, ingame.aram.overlay
    c.data.load(mini_dir)
    c.game.apply(ClientSnapshot(lcu_connected=True, phase="InProgress", queue_id=2400))
    c.coach.set_champion(2)
    c.coach.handle_cards(three_cards(102, 101, 103), GAME)  # 卡先认出来，对比过一会儿才算好
    assert wait_for(lambda: c.data.band_gaps is not None)
    views = {v.augment_id: v for v in page.visible_cards()}
    assert not views[102].band.isHidden() and "娱乐局用得更好" in views[102].band.text()
    assert views[101].band.isHidden() and views[103].band.isHidden()
    assert [b.band for b in overlay._badges] == ["娱乐局 +10.0", "", ""]
    overlay.grab()

    rows = {}
    for key in ("silver", "gold", "prismatic"):
        page.rarity_seg.buttons[key].click()
        rows.update({score.augment.id: gap.short if gap else "" for score, gap in page.rank_list.rows})
    assert rows[102] == "娱乐局 +10.0" and rows[101] == "" and rows[103] == ""
    page.rarity_seg.buttons["gold"].click()
    for width in (430, 560, 900):  # 窄的时候省掉「局数」一列，各种宽度都要能画出来
        page.rank_list.resize(width, page.rank_list.height())
        assert ("games" in page.rank_list._columns()) == (width > 600)
        assert not page.rank_list.grab().isNull()


def test_hero_wall_opens_champion_and_theme_switch(qapp, window, ingame, mini_dir):
    """首页英雄墙：按胜率排序、搜索、点一下切到该英雄的海克斯；深浅切换马上生效，游戏内提示保持深色。"""
    from grandmaster.ui.theme.fonts import SANS

    w, c, theme, overlay = window, window.c, window.theme, ingame.aram.overlay
    w.settings_page.look.set_appearance("dark")
    c.data.load(mini_dir)
    w.resize(1000, 700)
    w.show()
    qapp.processEvents()
    rates = [x.win_rate for x in w.heroes.wall.champions]
    assert len(rates) == 3 and rates == sorted(rates, reverse=True)
    assert len(w.heroes.wall._cells) == 3 and w.heroes.select_box.isHidden()
    assert w.champion_bar.isHidden()  # 首页不显示英雄页头

    w.heroes.search.setText("强")
    assert w.heroes.wall.first_match().name == "强英雄"
    w.heroes.open_first_match()
    assert c.coach.champion_id == w.heroes.wall.first_match().id == w.heroes.wall.selected
    assert w.page is w.augments and not w.champion_bar.isHidden()
    assert w.champion_bar.header.name.text() == "强英雄"

    # 选人结束后恢复首页标题
    c.coach.champSelectChanged.emit(None)
    assert "3 个英雄" in w.heroes.verdict.text()

    def fonts():
        labels = (w.sidebar.nick_label, w.heroes.verdict.main, w.augments.verdict.main, w.champion_bar.header.name, w.augments.cards[0].delta)
        return [(x.font().family(), x.font().pixelSize()) for x in labels]

    dark = theme.color("bg").lightness()
    before = fonts()
    assert before[2] == (SANS, 22)
    w.sidebar.btn_mode.click()
    qapp.processEvents()
    assert fonts() == before  # 换主题会重新应用样式表，字体不能被还原
    assert w.s.appearance == w.s.saved[-1]["appearance"] == "light"
    assert theme.color("bg").lightness() > 200 > dark
    assert w.settings_page.look.mode_seg.current == "light" and w.settings_page.look.mode_seg.buttons["light"].isChecked()
    assert overlay.theme.mode == "dark" and overlay.theme.color("bg").lightness() < 60
    for page in w.pages["aram"][:4]:
        w.show_page(page)
        w.grab()
    w.settings_page.look.set_appearance("dark")
    assert theme.color("bg").lightness() == dark


def test_four_cards_waiting_and_unread_notes(window, ingame, mini_dir):
    """四选一排成两行；有卡正在换时收起它和推荐；没认出来的要说明；提示画在卡片里面。"""
    from grandmaster.vision.aram.cards import standard_layouts

    w, c, overlay, game = window, window.c, ingame.aram.overlay, Rect(0, 0, 1920, 1080)
    c.data.load(mini_dir)
    c.coach.set_champion(1)

    def cards(ids):
        layout = standard_layouts(game)[len(ids) == 4]
        return [DetectedCard(a, "", 100, Box(layout.name(game, i).left, 430, 260, 32), "", layout.card(game, i))
                for i, a in enumerate(ids)]

    c.coach.handle_cards(cards((102, 101, 103, 105)), game)
    assert len(w.augments.visible_cards()) == 4
    grid = w.augments._card_grid
    assert [grid.getItemPosition(grid.indexOf(v))[:2] for v in w.augments.cards] == [(0, 0), (0, 1), (1, 0), (1, 1)]
    assert len(overlay._badges) == 4 and not overlay.grab().isNull()

    c.scan.cardsChanging.emit((102, 103, 105))
    assert [v.augment_id for v in w.augments.visible_cards()] == [102, 103, 105]
    assert "正在换" in w.augments.verdict.text() and "正在换" in overlay._summary
    assert [b.augment_id for b in overlay._badges] == [102, 103, 105] and not any(b.highlight for b in overlay._badges)

    c.coach.handle_cards(cards((102, 101, 401)), game)
    assert len(w.augments.visible_cards()) == 3 and "稀有度不同" in w.augments.verdict.sub.text()
    assert w.augments.cards[2].note.text().startswith("棱彩多算 1.8%") and not w.augments.cards[0].note.text()
    assert "棱彩多算 1.8%" in overlay._badges[2].stats
    c.coach.handle_cards(cards((102, 101, 103))[:2], game, 1)
    assert "1 张没认出来" in w.augments.verdict.sub.text() and "1 张没认出来" in overlay._summary

    c.scan.cardsChanging.emit(())  # 点选一张卡：先看不到，再关掉
    assert w.augments.visible_cards() == []
    c.scan.cardsGone.emit()
    assert not overlay.isVisible()
    assert len(w.augments.visible_cards()) == 2 and "推荐" in w.augments.verdict.text()  # 主界面留着最后一次比较


def test_turning_the_card_hints_off_and_on(window, ingame, mini_dir):
    """正在选海克斯时开关这项设置，画面上的提示马上跟着变。"""
    from grandmaster.ui.widgets.basic import Toggle

    c, overlay = window.c, ingame.aram.overlay
    c.data.load(mini_dir)
    c.coach.set_champion(1)
    c.coach.handle_cards(three_cards(102, 101, 103), GAME)
    toggle = next(t for t in window.settings_page.findChildren(Toggle) if t.text() == "在每张卡上显示海克斯建议")
    assert overlay.isVisible()
    toggle.setChecked(False)
    assert not overlay.isVisible() and overlay._badges == []
    toggle.setChecked(True)
    assert overlay.isVisible() and len(overlay._badges) == 3


def test_settings_are_grouped_by_mode(window):
    """设置分成通用、大乱斗、云顶三组，一次只显示一组；两边数据的状态都能看到。"""
    from grandmaster.ui.widgets.basic import Toggle

    page = window.settings_page
    shown = lambda: [k for k, box in page.groups.items() if not box.isHidden()]
    assert shown() == ["common"]
    for key in ("aram", "tft", "common"):
        page.tabs.buttons[key].click()
        assert shown() == [key]
    toggles = {k: [t.text() for t in box.findChildren(Toggle)] for k, box in page.groups.items()}
    assert any("跟着切过去" in t for t in toggles["common"]) and any("自动识别海克斯" in t for t in toggles["aram"])
    assert len(toggles["tft"]) == 5 and any("走来走去" in t for t in toggles["tft"]) and any("开打与结束画面" in t for t in toggles["tft"])
    assert any("两个两星" in t for t in toggles["tft"]) and any("更优站位" in t for t in toggles["tft"]) and any("离线中文语音" in t for t in toggles["tft"])
    window.c.statusChanged.emit("data", "16.99 版本")
    window.c.statusChanged.emit("tft", "云顶 19.2")
    assert window.aram_settings.data_text.text() == "16.99 版本" and window.tft_settings.data_text.text() == "云顶 19.2"


def test_manual_compare_sits_next_to_the_verdict(qapp, window):
    """不在选卡时，海克斯页只留一句说明，排行紧跟在下面。"""
    window.resize(1180, 800)
    window.show()
    window.show_page(window.augments)
    qapp.processEvents()
    page = window.augments
    y = lambda x: x.mapTo(page, x.rect().topLeft()).y()
    assert abs(y(page.sim_input) - y(page.verdict)) < 4 and page.sim_input.x() > page.verdict.x()
    assert y(page.rarity_seg) < 150 and not page.rank_empty.isHidden() and "选好英雄" in page.rank_empty.text.text()
