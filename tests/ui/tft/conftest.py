"""云顶界面测试共用：主窗口打开时，本机上已经有云顶的资料和统计。"""

import pytest

from tests.data.tft import stats_raw


@pytest.fixture()
def settings(settings):
    stats_raw.write_tft(settings.resolved_data_dir() / "tft")
    return settings
