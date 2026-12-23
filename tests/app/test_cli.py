from hexaram.app.cli import main


def test_cli_commands(mini_dir, capsys):
    assert main(["--data", str(mini_dir), "champs", "--top", "2"]) == 0
    out = capsys.readouterr().out
    assert "强英雄" in out and "冷门" in out and "弱英雄" not in out

    assert main(["--data", str(mini_dir), "augments", "强英雄", "--rarity", "gold"]) == 0
    out = capsys.readouterr().out
    assert out.index("金色甲") < out.index("金色乙")

    assert main(["--data", str(mini_dir), "pick", "强英雄", "金色乙", "金色甲", "金色丙"]) == 0
    out = capsys.readouterr().out
    assert "推荐「金色甲」" in out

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
    monkeypatch.setenv("HEXARAM_BUNDLED_DATA", str(package))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "home"))
    monkeypatch.setattr("requests.Session.get", lambda *a, **k: 1 / 0)
    assert main(["tft", "show", "无尽之刃"]) == 0 and main(["tft", "comps", "--top", "2"]) == 0
    out = capsys.readouterr().out
    assert "成装" in out and "19.2" in out and "正在下载" not in out
