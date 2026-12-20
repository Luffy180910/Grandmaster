"""生成程序图标 packaging/app.ico（打包前运行）。"""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def main() -> None:
    from PIL import Image
    from PySide6.QtGui import QGuiApplication

    from hexaram.ui.theme import Theme, app_icon

    app = QGuiApplication([])  # noqa: F841
    icon = app_icon(Theme.create())
    png = ROOT / "packaging" / "app_icon.png"
    icon.pixmap(256, 256).save(str(png), "PNG")
    Image.open(png).save(ROOT / "packaging" / "app.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("packaging/app.ico")


if __name__ == "__main__":
    main()
