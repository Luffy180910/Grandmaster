"""截屏识别。matcher 不依赖截屏/OCR 库；capture、ocr、scanner 需要 gui/winocr 依赖。"""

from hexaram.vision.matcher import AugmentMatcher, Box, DetectedCard, OcrLine, normalize

__all__ = ["AugmentMatcher", "Box", "DetectedCard", "OcrLine", "normalize"]
