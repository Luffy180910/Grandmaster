"""多久没确认过数据是最新的。"""

import math

from grandmaster.data.freshness import CheckLog


def test_check_log(tmp_path):
    now = [1_000_000.0]
    path = tmp_path / "sub" / "checks.json"
    log = CheckLog(path, clock=lambda: now[0])
    assert log.hours_since("app") == math.inf and log.due("app", 1)  # 从来没查过
    log.done("app")
    assert not log.due("app", 20) and log.due("aram", 20)  # 各记各的
    now[0] += 20 * 3600
    assert log.due("app", 20) and not CheckLog(path, clock=lambda: now[0]).due("app", 21)  # 重新打开程序还记得


def test_packaging_counts_as_a_check(tmp_path):
    now = [1_000_000.0]
    log = CheckLog(tmp_path / "checks.json", packaged_at=now[0] - 2 * 3600, clock=lambda: now[0])
    assert round(log.hours_since("aram")) == 2
    assert log.due("tft", 24 * 365, packaged=False)  # 不在安装包里的，打包那天不算
    now[0] -= 5 * 3600  # 电脑时间比打包时间还早：当作没查过，不能一直不查
    assert log.due("aram", 24 * 365)


def test_broken_file_is_ignored(tmp_path):
    path = tmp_path / "checks.json"
    for text in ("", "[]", '{"app": "昨天"}', "{"):
        path.write_text(text, encoding="utf-8")
        assert CheckLog(path).due("app", 1)
