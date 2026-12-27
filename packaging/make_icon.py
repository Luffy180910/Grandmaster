"""重新生成程序图标 packaging/app.ico。只有改了图标的样子才需要运行，结果要提交到仓库。

打包时不重新画：同样的代码在不同机器上画出来可能差几个像素，图标又会写进启动器和主程序文件，文件一变就要重新下载
（见 docs/dev/release.md）。每个尺寸分别写入 .ico，16 到 32 像素是半身像，48 像素起是全身。
"""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def main() -> None:
    from PIL import Image
    from PySide6.QtGui import QGuiApplication, QImage

    from grandmaster.ui.theme.app_icon import SIZES, app_icon

    app = QGuiApplication([])  # noqa: F841
    icon = app_icon()
    ordered = sorted(SIZES, reverse=True)
    frames = []
    for s in ordered:
        qimg = icon.pixmap(s, s).toImage().convertToFormat(QImage.Format_RGBA8888)
        frames.append(Image.frombytes("RGBA", (s, s), bytes(qimg.constBits())).copy())
    frames[0].save(ROOT / "packaging" / "app.ico", format="ICO", append_images=frames[1:], sizes=[(s, s) for s in ordered])
    print("packaging/app.ico")


if __name__ == "__main__":
    main()
