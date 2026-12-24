"""保存排查用的截图，方便对照真实画面校准卡框位置和卡名识别。

只保存选卡界面所在的区域（不是整个屏幕），每张配一个同名 .txt 写明窗口大小、排法、每张卡的读数。
只留在本机，只保留最近 ``keep`` 张。
"""

from __future__ import annotations

import time
from pathlib import Path

from grandmaster.geometry import Rect
from grandmaster.vision.aram.scanner import ScanResult

DEFAULT_KEEP = 40


def save_scan_debug(directory: str | Path, result: ScanResult, region: Rect, image, reason: str,
                    keep: int = DEFAULT_KEEP) -> Path:
    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True)
    now = time.time()
    base = folder / f"{time.strftime('%Y%m%d-%H%M%S', time.localtime(now))}-{int(now * 1000) % 1000:03d}-{reason}"
    image.convert("RGB").save(base.with_suffix(".jpg"), "JPEG", quality=90)

    w, layout = result.window, result.layout
    lines = [
        f"原因：{reason}",
        f"游戏窗口：{w.width}x{w.height}，位置 ({w.left}, {w.top})",
        f"截图区域：{region.width}x{region.height}，位置 ({region.left}, {region.top})",
        f"耗时：{result.elapsed_ms:.0f} ms，读了 {result.reads} 张",
        "没有看到选卡界面" if layout is None else
        f"排法：{layout.count} 张，卡名高度 {layout.name_y:.0f}，缩放 {layout.scale:.3f}，"
        + ("看到卡框" if layout.framed else "没看到卡框，从卡名推出来的"),
    ]
    for i, slot in enumerate(result.slots, 1):
        if slot.card is not None:
            lines.append(f"  第 {i} 张：{slot.card.name}（{slot.card.score:.0f}）")
        elif not slot.visible:
            lines.append(f"  第 {i} 张：看不到（被挡住或正在换）")
        else:
            lines.append(f"  第 {i} 张：没认出来，读到 {'、'.join(t or '空' for t in slot.texts) or '（还没读）'}")
    base.with_suffix(".txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    shots = sorted(folder.glob("*.jpg"))
    for old in shots[: max(0, len(shots) - keep)]:
        for p in (old, old.with_suffix(".txt")):
            try:
                p.unlink()
            except OSError:
                pass
    return base.with_suffix(".jpg")
