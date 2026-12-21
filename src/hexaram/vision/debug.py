"""保存识别不完整的截图，方便对照真实画面校准截图区域和卡名匹配。

只保存截图区域（不是整个屏幕），每张配一个同名 .txt 写明窗口大小、耗时、OCR 读到的文字和匹配结果。
只保留最近 ``keep`` 张。
"""

from __future__ import annotations

import time
from pathlib import Path

DEFAULT_KEEP = 40


def save_scan_debug(directory: str | Path, result, reason: str, keep: int = DEFAULT_KEEP) -> Path | None:
    """result 为 hexaram.vision.scanner.ScanResult；没有截图时返回 None。"""
    image = getattr(result, "image", None)
    if image is None:
        return None
    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S") + f"-{int(time.time() * 1000) % 1000:03d}"
    base = folder / f"{stamp}-{reason}"
    image.convert("RGB").save(base.with_suffix(".jpg"), "JPEG", quality=85)

    w, r = result.window, result.region
    lines = [
        f"原因：{reason}",
        f"游戏窗口：{w.width}x{w.height}，位置 ({w.left}, {w.top})",
        f"截图区域：{r.width}x{r.height}，位置 ({r.left}, {r.top})，{'只看卡名那一条' if result.strip else '完整区域'}",
        f"耗时：{result.elapsed_ms:.0f} ms",
        f"匹配到 {len(result.cards)} 张：" + "、".join(f"{c.name}（{c.score:.0f}，原文「{c.text}」）" for c in result.cards),
        "",
        "OCR 读到的文字（坐标为屏幕像素）：",
    ]
    for ln in result.lines:
        b = ln.box
        lines.append(f"  [{b.x:.0f},{b.y:.0f} {b.w:.0f}x{b.h:.0f}] {ln.text}")
    base.with_suffix(".txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    shots = sorted(folder.glob("*.jpg"))
    for old in shots[: max(0, len(shots) - keep)]:
        for p in (old, old.with_suffix(".txt")):
            try:
                p.unlink()
            except OSError:
                pass
    return base.with_suffix(".jpg")
