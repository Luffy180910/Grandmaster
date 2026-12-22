"""海克斯大乱斗（ARAM: Mayhem）国服桌面助手。

模块划分：

- ``hexaram.data``    数据下载、校验与加载（数据来自 github.com/czgreat/aramhex-data）
- ``hexaram.engine``  推荐引擎：贝叶斯收缩评分、重随期望值、换人与出装建议
- ``hexaram.lcu``     英雄联盟客户端本地接口（只读）
- ``hexaram.live``    游戏内 Live Client Data API（只读）
- ``hexaram.vision``  截屏 + OCR 识别海克斯三选一
- ``hexaram.ui``      PySide6 主面板与悬浮窗

核心模块（data / engine / lcu / live / vision.matcher）不依赖 Qt 和 Windows，
可以在任何平台上运行和测试。
"""

__version__ = "0.11.0"

MAYHEM_QUEUE_IDS = (2400,)
MAYHEM_GAME_MODE = "KIWI"
