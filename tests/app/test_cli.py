from grandmaster.app.cli import main


def test_cli_commands(mini_dir, capsys):
    assert main(["--data", str(mini_dir), "champs", "--top", "2"]) == 0
    out = capsys.readouterr().out
    assert "强英雄" in out and "冷门" in out and "弱英雄" not in out

    assert main(["--data", str(mini_dir), "augments", "强英雄", "--rarity", "gold"]) == 0
    out = capsys.readouterr().out
    assert out.index("金色甲") < out.index("金色乙")

    assert main(["--data", str(mini_dir), "pick", "强英雄", "金色乙", "金色甲", "金色丙"]) == 0
    out = capsys.readouterr().out
    assert "推荐拿「金色甲」" in out

    assert main(["--data", str(mini_dir), "build", "强英雄", "--owned", "命运之武器"]) == 0
    out = capsys.readouterr().out
    assert "中娅沙漏" in out and "命运之武器" in out


def test_cli_unknown_champion(mini_dir):
    import pytest

    with pytest.raises(SystemExit):
        main(["--data", str(mini_dir), "augments", "不存在的英雄"])


def test_cli_tft_reads_the_bundle(tmp_path, monkeypatch, capsys):
    """没下载过也能查：用安装包自带的，不联网。"""
    from tests.data.tft import stats_raw

    package = tmp_path / "package"
    stats_raw.write_tft(package / "tft")
    (package / "latest.json").write_text("{}", encoding="utf-8")
    monkeypatch.setenv("GRANDMASTER_BUNDLED_DATA", str(package))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "home"))
    monkeypatch.setattr("requests.Session.get", lambda *a, **k: 1 / 0)
    assert main(["tft", "show", "无尽之刃"]) == 0 and main(["tft", "comps", "--top", "2"]) == 0
    out = capsys.readouterr().out
    assert "成装" in out and "19.2" in out and "正在下载" not in out


def test_cli_tft_client_never_prints_secrets(monkeypatch, capsys):
    from grandmaster.app.cli import main
    from grandmaster.game.lcu import LcuClient
    from grandmaster.system import process
    from tests.data.tft.history_raw import game, payload

    monkeypatch.setattr(process, "process_ids", lambda name: [])
    assert main(["tft", "client"]) == 1 and "没有运行" in capsys.readouterr().out
    monkeypatch.setattr(process, "process_ids", lambda name: [7])
    monkeypatch.setattr(process, "command_line", lambda pid: None)
    assert main(["tft", "client"]) == 1 and "管理员" in capsys.readouterr().out
    monkeypatch.setattr(process, "command_line", lambda pid: "-LeagueClientPort=51234 -LeagueClientAuthToken=secret")
    monkeypatch.setattr(LcuClient, "my_tft_matches", lambda self: ("my-puuid", payload(game("A", 1_000_000, me="my-puuid"))))
    assert main(["tft", "client"]) == 0
    out = capsys.readouterr().out
    assert "读到 1 局" in out and "第 3 名" in out and "伤害 120，淘汰 2，剩余金币 4，最后回合 36（6-4）" in out
    assert "gold_left" in out and "tier_current" in out and "98765" not in out  # 有哪些项列出来，好核对国服的写法；不写内容
    assert not any(x in out for x in ("secret", "51234", "my-puuid", "名字"))


def test_cli_lcu_counts_my_own_games(tmp_path, monkeypatch, capsys):
    from grandmaster.app.cli import main
    from grandmaster.game import lcu
    from grandmaster.game.live import LiveClient
    from tests.data.aram.match_raw import ME, match, payload
    from tests.helpers import FakeClient

    client = FakeClient(tmp_path)
    monkeypatch.setattr(lcu, "find_credentials", lambda dirs: lcu.LcuCredentials(client.server.server_port, "secret", "http"))
    monkeypatch.setattr(LiveClient, "state", lambda self: None)
    try:
        assert main(["lcu"]) == 0 and "战绩：客户端没有给" in capsys.readouterr().out
        client.routes["/lol-summoner/v1/current-summoner"] = {"puuid": ME}
        client.routes[f"/lol-match-history/v1/products/lol/{ME}/matches"] = payload(
            match(1, 1), match(2, 2, augments=()), match(3, 3, mode="CLASSIC", queue=420))
        assert main(["lcu"]) == 0
    finally:
        client.server.shutdown()
    out = capsys.readouterr().out
    assert "2 局海斗，其中 1 局有海克斯" in out and ME not in out and "secret" not in out
