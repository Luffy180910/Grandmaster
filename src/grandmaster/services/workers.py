"""后台线程池。

几个池互相独立：联网再慢，也不会耽误读客户端和截屏识别。
"""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor

from grandmaster.system.log import log


class Pool(ThreadPoolExecutor):
    """任务里没接住的报错写进运行日志，不然谁也不知道：结果没有人去取。"""

    def submit(self, fn, /, *args, **kwargs) -> Future:
        future = super().submit(fn, *args, **kwargs)
        future.add_done_callback(_note_error)
        return future


def _note_error(future: Future) -> None:
    error = None if future.cancelled() else future.exception()
    if error is not None:
        log.error("后台任务出错", exc_info=error)


class Workers:
    def __init__(self) -> None:
        self.net = Pool(max_workers=2, thread_name_prefix="grandmaster-net")  # 数据和程序更新
        self.poll = Pool(max_workers=1, thread_name_prefix="grandmaster-poll")  # 读客户端
        self.ocr = Pool(max_workers=1, thread_name_prefix="grandmaster-ocr")  # 截屏识别，以及读分段数据、存排查截图
        self.chat = Pool(max_workers=1, thread_name_prefix="grandmaster-chat")  # 发快捷短语，按了就要马上发
        self.report = Pool(max_workers=1, thread_name_prefix="grandmaster-report")  # 存出错记录。别的池卡住了才更要存得下来
        self.pools = (self.net, self.poll, self.ocr, self.chat, self.report)

    def shutdown(self) -> None:
        for pool in self.pools:
            pool.shutdown(wait=False, cancel_futures=True)
