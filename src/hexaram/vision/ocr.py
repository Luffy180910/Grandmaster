"""OCR 后端。

- ``WindowsOcrBackend``：Windows 10/11 自带的 Windows.Media.Ocr（通过 pywinrt 调用），
  体积小、速度快；需要系统装有对应语言的 OCR 组件（中文 Windows 默认就有简体中文）。
- ``RapidOcrBackend``：基于 ONNX 的离线 OCR（rapidocr_onnxruntime），中文效果好，安装包大一些。

所有后端输入 PIL.Image，输出 :class:`~hexaram.vision.matcher.OcrLine` 列表（坐标相对输入图像）。
"""

from __future__ import annotations

import asyncio
import sys
from typing import Protocol

from hexaram.vision.matcher import Box, OcrLine


class OcrUnavailable(RuntimeError):
    pass


ZH_OCR_MISSING = (
    "系统没有安装中文（简体）的文字识别组件（已安装：{installed}）。安装方法任选一种：\n"
    "1. 设置 → 时间和语言 → 语言和区域 → 中文(简体，中国) 右边的「…」→ 语言选项 → 光学字符识别 → 下载；\n"
    "2. 以管理员身份打开 PowerShell，运行：Add-WindowsCapability -Online -Name \"Language.OCR~~~zh-CN~0.0.1.0\"\n"
    "装好后回到这里点「重新初始化 OCR」。"
)


def _ensure_com() -> None:
    """后台线程里调用 WinRT 前先把当前线程加入多线程 COM 套间（已初始化时无副作用）。"""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.ole32.CoInitializeEx(None, 0)  # COINIT_MULTITHREADED
    except Exception:
        pass


def ocr_diagnostics() -> dict:
    """排查 OCR 问题用：系统、是否打包运行、pywinrt 能否导入、系统装了哪些 OCR 语言。"""
    import platform
    import traceback

    info: dict = {
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "frozen": bool(getattr(sys, "frozen", False)),
    }
    if sys.platform != "win32":
        info["winrt"] = "不是 Windows"
        return info
    try:
        _ensure_com()
        from winrt.windows.globalization import Language
        from winrt.windows.media.ocr import OcrEngine

        info["winrt"] = "ok"
        info["ocr_languages"] = [lang.language_tag for lang in OcrEngine.available_recognizer_languages]
        info["zh_supported"] = bool(OcrEngine.is_language_supported(Language("zh-Hans-CN")))
    except Exception:
        info["winrt"] = traceback.format_exc(limit=6)
    try:
        import rapidocr_onnxruntime  # noqa: F401

        info["rapidocr"] = "ok"
    except ImportError:
        info["rapidocr"] = "未安装"
    return info


class OcrBackend(Protocol):
    name: str

    def recognize(self, image) -> list[OcrLine]: ...


class WindowsOcrBackend:
    name = "Windows OCR"

    def __init__(self, language: str = "zh-Hans-CN") -> None:
        if sys.platform != "win32":
            raise OcrUnavailable("Windows OCR 只能在 Windows 上使用")
        _ensure_com()
        try:
            from winrt.windows.globalization import Language
            from winrt.windows.media.ocr import OcrEngine
        except ImportError as exc:
            raise OcrUnavailable(f"无法加载 Windows OCR 组件（pywinrt）：{exc}") from exc

        engine = None
        lang = Language(language)
        if OcrEngine.is_language_supported(lang):
            engine = OcrEngine.try_create_from_language(lang)
        if engine is None and language.lower().startswith("zh"):
            # 海克斯名是中文，用英文引擎识别不出来，直接提示安装中文识别组件
            installed = "、".join(l.language_tag for l in OcrEngine.available_recognizer_languages) or "无"
            raise OcrUnavailable(ZH_OCR_MISSING.format(installed=installed))
        if engine is None:
            engine = OcrEngine.try_create_from_user_profile_languages()
        if engine is None:
            raise OcrUnavailable(f"系统没有可用的 OCR 语言（需要 {language}）")
        self.engine = engine
        self.language = engine.recognizer_language.language_tag
        try:
            dim = OcrEngine.max_image_dimension
            self.max_dim = int(dim() if callable(dim) else dim) or 2600
        except Exception:
            self.max_dim = 2600

    def recognize(self, image) -> list[OcrLine]:
        from PIL import Image
        from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap

        _ensure_com()
        from winrt.windows.storage.streams import DataWriter

        img = image.convert("RGBA")
        scale = 1.0
        if max(img.size) > self.max_dim:
            scale = self.max_dim / max(img.size)
            img = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)
        r, g, b, a = img.split()
        bgra = Image.merge("RGBA", (b, g, r, a)).tobytes()

        writer = DataWriter()
        writer.write_bytes(bgra)
        buffer = writer.detach_buffer()
        bitmap = SoftwareBitmap.create_copy_from_buffer(
            buffer, BitmapPixelFormat.BGRA8, img.width, img.height, BitmapAlphaMode.PREMULTIPLIED
        )

        async def _run():
            return await self.engine.recognize_async(bitmap)

        result = asyncio.run(_run())
        out: list[OcrLine] = []
        for line in result.lines:
            words = list(line.words)
            if not words:
                continue
            box = None
            for w in words:
                r_ = w.bounding_rect
                wb = Box(r_.x / scale, r_.y / scale, r_.width / scale, r_.height / scale)
                box = wb if box is None else box.union(wb)
            out.append(OcrLine(text=line.text, box=box))
        return out


class RapidOcrBackend:
    name = "RapidOCR"

    def __init__(self) -> None:
        try:
            from rapidocr_onnxruntime import RapidOCR  # 1.x

            self._v2 = False
        except ImportError:
            try:
                from rapidocr import RapidOCR  # 2.x / 3.x

                self._v2 = True
            except ImportError as exc:
                raise OcrUnavailable("未安装（可选的备用引擎）") from exc
        self.engine = RapidOCR()

    def recognize(self, image) -> list[OcrLine]:
        import numpy as np

        arr = np.asarray(image.convert("RGB"))[:, :, ::-1].copy()  # RGB → BGR（OpenCV 约定）
        out: list[OcrLine] = []
        if self._v2:
            res = self.engine(arr)
            boxes = getattr(res, "boxes", None)
            txts = getattr(res, "txts", None) or ()
            scores = getattr(res, "scores", None) or ()
            if boxes is None:
                return out
            for pts, text, score in zip(boxes, txts, scores):
                out.append(OcrLine(text=str(text), box=_quad_to_box(pts), confidence=float(score)))
        else:
            result, _elapse = self.engine(arr)
            for pts, text, score in result or ():
                out.append(OcrLine(text=str(text), box=_quad_to_box(pts), confidence=float(score)))
        return out


def _quad_to_box(pts) -> Box:
    xs = [float(p[0]) for p in pts]
    ys = [float(p[1]) for p in pts]
    return Box(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


def create_backend(name: str = "auto", language: str = "zh-Hans-CN") -> OcrBackend:
    """按名称创建 OCR 后端；auto 依次尝试 Windows OCR 和 RapidOCR。"""
    errors: list[str] = []
    order = {"auto": ("windows", "rapidocr"), "windows": ("windows",), "rapidocr": ("rapidocr",)}.get(name)
    if order is None:
        raise OcrUnavailable(f"未知的 OCR 后端：{name}")
    labels = {"windows": "Windows OCR", "rapidocr": "RapidOCR"}
    for candidate in order:
        try:
            if candidate == "windows":
                return WindowsOcrBackend(language)
            return RapidOcrBackend()
        except OcrUnavailable as exc:
            errors.append(f"{labels[candidate]}：{exc}")
        except Exception as exc:  # pywinrt 版本差异、系统组件异常等
            errors.append(f"{labels[candidate]}：{exc.__class__.__name__}: {exc}")
    raise OcrUnavailable("\n".join(errors))
