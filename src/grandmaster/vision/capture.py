"""截取屏幕的一块区域（mss）。坐标为屏幕物理像素。"""

from __future__ import annotations

import threading

from grandmaster.geometry import Rect


def primary_monitor() -> Rect:
    import mss

    with mss.mss() as sct:
        m = sct.monitors[1]
        return Rect(m["left"], m["top"], m["width"], m["height"])


_local = threading.local()


def _sct():
    """每个线程一个 mss 实例（mss 不能跨线程用，每次新建又要重新申请设备上下文，比较慢）。"""
    sct = getattr(_local, "sct", None)
    if sct is None:
        import mss

        sct = _local.sct = mss.mss()
    return sct


def grab(rect: Rect):
    """截取屏幕区域，返回 PIL.Image（RGB）。可在任意线程调用。"""
    from PIL import Image

    box = {"left": rect.left, "top": rect.top, "width": rect.width, "height": rect.height}
    try:
        shot = _sct().grab(box)
    except Exception:
        from mss.exception import ScreenShotError

        _local.sct = None  # 显示器变化等情况下旧实例可能失效，重建一次
        try:
            shot = _sct().grab(box)
        except ScreenShotError as exc:  # 锁屏、系统在问要不要用管理员身份时截不了，和连不上一样不算程序出错
            raise OSError(f"截屏没成功：{exc}") from exc
    return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
