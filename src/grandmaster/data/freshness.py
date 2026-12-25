"""上次确认「手上的是最新」是什么时候，用来少联网。

数据和图标都在安装包里，跟着新版本一起更新，所以平时每天看一次有没有新版本就够了；数据隔了很久没确认过
（比如一直连不上更新）才单独去查。打包那天也算确认过一次，因为包里的数据就是那天现下载的。
"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Callable


class CheckLog:
    """记在用户目录的一个小文件里。只在主线程用。"""

    def __init__(self, path: str | Path, packaged_at: float = 0.0, clock: Callable[[], float] = time.time) -> None:
        self.path, self.packaged_at, self._clock = Path(path), packaged_at, clock
        self._times = _read(self.path)

    def hours_since(self, what: str, packaged: bool = True) -> float:
        """多少小时没确认过。从来没有过、或者记的时间比现在还晚（改过电脑时间）时返回无穷大。

        packaged：这样东西在不在安装包里。不在的话，打包那天不算确认过。
        """
        last = max(self.packaged_at if packaged else 0.0, self._times.get(what, 0.0))
        gap = self._clock() - last
        return gap / 3600 if last > 0 and gap >= 0 else math.inf

    def due(self, what: str, hours: float, packaged: bool = True) -> bool:
        return self.hours_since(what, packaged) >= hours

    def done(self, what: str) -> None:
        self._times[what] = self._clock()
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self._times), encoding="utf-8")
        except OSError:
            pass  # 记不下来只是下次多查一回


def _read(path: Path) -> dict[str, float]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return {str(k): float(v) for k, v in raw.items()}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}
