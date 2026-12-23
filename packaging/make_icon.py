"""重新生成程序图标 packaging/app.ico。只有改了图标的样子才需要运行，结果要提交到仓库。

打包时不重新画：同样的代码在不同机器上画出来会差十几个像素，图标又会写进两个程序文件，文件一变就要重新下载；
Velopack 1.2 遇到其中那个中文名的文件变了，还会连增量包都生成不出来（见 AGENTS.md 第 7 节）。
"""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
SIZES = (16, 24, 32, 48, 64, 128, 256)


def main() -> None:
    from PIL import Image
    from PySide6.QtGui import QGuiApplication

    from hexaram.ui.theme import Theme, app_icon

    app = QGuiApplication([])  # noqa: F841
    icon = app_icon(Theme.create())
    png = ROOT / "packaging" / "app_icon.png"
    icon.pixmap(256, 256).save(str(png), "PNG")
    Image.open(png).save(ROOT / "packaging" / "app.ico", sizes=[(s, s) for s in SIZES])
    print("packaging/app.ico")


if __name__ == "__main__":
    main()
