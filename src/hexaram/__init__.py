"""海克斯大乱斗（ARAM: Mayhem）国服桌面助手。

分层（上面的可以用下面的，反过来不行，``tests/test_architecture.py`` 会检查）：

- ``app``       程序入口：桌面程序、命令行、打包后的自检
- ``ui``        界面：主窗口、两个模式的页面、控件、主题、叠在游戏上的提示
- ``services``  后台服务：读客户端、截屏识别的时机、数据和程序更新、一局游戏的进展
- ``engine``    推荐计算：海克斯评分、重随期望、换人、出装
- ``vision``    截屏、文字识别、卡名匹配
- ``game``      客户端和游戏内的本地接口（除了接受对局，只读）
- ``data``      统计数据的下载、校验与加载（来自 github.com/czgreat/aramhex-data）
- ``system``    操作系统：找窗口、热键、只开一个程序、自动更新
- ``geometry``、``config``、``version``  各层共用的基础

``engine``、``vision``、``game``、``data`` 不依赖 Qt，除了截屏和 Windows OCR 也不依赖 Windows，可以在任何平台上测试。
"""

__version__ = "0.20.0"

MAYHEM_QUEUE_IDS = (2400,)
MAYHEM_GAME_MODE = "KIWI"
# 云顶的匹配、排位、狂暴模式、双人作战。这是外服的编号，国服还没在真实客户端上核对过：
# 用 `hexaram lcu` 能看到当前队列编号和判断结果，不一样时改设置文件里的 tft_queue_ids
TFT_QUEUE_IDS = (1090, 1100, 1130, 1160)
