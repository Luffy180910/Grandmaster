"""快捷发话连界面一起真的走一遍：真的窗口、真的鼠标和键盘，只有游戏是假的。最后一行是结果。

由 test_chat_on_windows.py 单独开一个进程来跑，也可以自己在 Windows 上运行看看（几秒钟，别碰键盘和鼠标）。
"""

from __future__ import annotations

import ctypes
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from PySide6.QtWidgets import QApplication  # noqa: E402

from grandmaster.config import Settings  # noqa: E402
from grandmaster.services.controller import Controller  # noqa: E402
from grandmaster.services.models import ClientSnapshot  # noqa: E402
from grandmaster.system.windows import GAME_WINDOW_CLASS  # noqa: E402
from grandmaster.ui.ingame.layer import InGameLayer  # noqa: E402
from grandmaster.ui.theme import Theme  # noqa: E402
from tests.system.game_window import FakeGame, Hand  # noqa: E402

F6 = (0x75, 0x40)


def main() -> int:
    app = QApplication([])
    settings = Settings(data_dir=tempfile.mkdtemp(), auto_update_data=False, auto_update_app=False, ocr_backend="none", quick_chat=True)
    settings.save = lambda *a, **k: None
    controller = Controller(settings)
    ingame = InGameLayer(controller, Theme.create())
    hand, set_mouse, got = Hand(), ctypes.windll.user32.SetCursorPos, {}
    with FakeGame(GAME_WINDOW_CLASS) as game:
        def until(condition, seconds: float = 3.0) -> bool:
            return game.pump(seconds, lambda: (app.processEvents(), condition())[1])

        controller.chat.start()
        controller.game.apply(ClientSnapshot(lcu_connected=True, phase="InProgress"))
        set_mouse(500, 250)
        until(lambda: False, 0.5)
        hand.press(*F6)
        panel = ingame.chat.panel
        got["opened"] = until(panel.isVisible)
        until(lambda: False, 0.2)
        got["starts_on"] = controller.chat.pointed
        got["game_still_in_front"] = game.in_front()
        got["pointed"] = []
        k = panel.devicePixelRatio()
        for row in (0, 4, 2):
            y = panel.y() + panel.phrases.y() + int((row + 0.5) * panel.phrases.ROW_H)
            set_mouse(int((panel.x() + 80) * k), int(y * k))
            until(lambda row=row: controller.chat.pointed == row, 1.0)
            got["pointed"].append(controller.chat.pointed)
        hand.release(*F6)
        until(lambda: bool(game.said))
        until(lambda: False, 0.3)
        got["said"], got["visible_after"] = game.said, panel.isVisible()
        got["last"], got["game"] = controller.chat.last, repr(game)
        controller.chat.stop()
    hand.let_go()
    print(json.dumps(got, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    import os

    os._exit(code)  # 不等后台线程
