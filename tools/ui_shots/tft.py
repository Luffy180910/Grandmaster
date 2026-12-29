"""云顶的每一页。"""

from __future__ import annotations

from grandmaster.data.tft.journal import Journal
from ui_shots import tft_data
from ui_shots.stage import Stage


def shoot(stage: Stage) -> None:
    stage.window.set_game_mode("tft")
    stage.wait(lambda: stage.c.tft.stats is not None)
    _statistics(stage)
    _my_games(stage)
    stage.window.set_game_mode("aram")


def _statistics(stage: Stage) -> None:
    w, tft = stage.window, stage.c.tft
    comps, units, items, augments = w.tft_comps, w.tft_units, w.tft_items, w.tft_augments
    stage.shot("7-tft-comps", comps)
    comps.entries[0].toggle()
    stage.shot("7-tft-comps-open", comps)
    comps.entries[0].toggle()
    next(e for e in comps.entries if len(e.rating.comp.flex) > 2).toggle()
    stage.shot("7-tft-comps-flex", comps)
    comps.search.setText("阿狸")
    stage.shot("7-tft-comps-search", comps)
    comps.search.setText("")
    tft.set_rank("chal")
    stage.shot("7-tft-comps-rank", comps)
    tft.set_rank("master")
    stage.shot("8-tft-units", units)
    units.open_unit(tft.catalog.units_named("阿狸")[0].id)
    stage.shot("8-tft-unit", units)
    stage.shot("9-tft-items", items)
    items.show_kind("artifact")
    stage.shot("9-tft-artifacts", items)
    items.search.setText("反曲之弓")
    stage.shot("9-tft-items-search", items)
    stage.shot("9-tft-augments", augments)
    augments.search.setText("金币")
    stage.shot("9-tft-augments-search", augments)
    if stage.c.tft_sim.is_available():
        w.tft_sim.refresh()
        stage.wait(lambda: stage.c.tft_sim.latest is not None)
        stage.shot("9-tft-sim", w.tft_sim)
    w.tft_odds.refresh()
    stage.shot("9-tft-odds", w.tft_odds)


def _my_games(stage: Stage) -> None:
    w, c = stage.window, stage.c
    games, data = w.tft_games, w.tft_data

    def use(journal, *details) -> None:
        c.journal.journal = journal
        if details:
            (c.journal.details,) = details
        c.journal.changed.emit()

    use(Journal(stage.home / "没有的.json"))
    stage.shot("9-tft-games-empty", games)
    stage.shot("9-tft-data-empty", data)
    use(*tft_data.my_games(c.tft.catalog, stage.home))
    stage.shot("9-tft-games", games)
    use(*tft_data.my_games(c.tft.catalog, stage.home, 60, c.tft.ratings))
    stage.shot("9-tft-data", data)
    data.head.buttons[2].click()  # 按名次排
    data.tabs.buttons["ranked"].click()
    stage.shot("9-tft-data-place", data)
    data.tabs.buttons["other"].click()
    stage.shot("9-tft-data-other", data)
    data.tabs.buttons["all"].click()
    data.rows[0].clicked.emit()
    stage.shot("9-tft-data-game", games)
