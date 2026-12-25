"""后台线程池。

几个池互相独立：联网再慢，也不会耽误读客户端和截屏识别。
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor


class Workers:
    def __init__(self) -> None:
        self.net = ThreadPoolExecutor(max_workers=2, thread_name_prefix="grandmaster-net")  # 数据和程序更新
        self.poll = ThreadPoolExecutor(max_workers=1, thread_name_prefix="grandmaster-poll")  # 读客户端
        self.ocr = ThreadPoolExecutor(max_workers=1, thread_name_prefix="grandmaster-ocr")  # 截屏识别，以及读分段数据、存排查截图
        self.chat = ThreadPoolExecutor(max_workers=1, thread_name_prefix="grandmaster-chat")  # 发快捷短语，按了就要马上发

    def shutdown(self) -> None:
        for pool in (self.net, self.poll, self.ocr, self.chat):
            pool.shutdown(wait=False, cancel_futures=True)
