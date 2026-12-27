"""把每个页面和游戏内面板渲染成图片，改界面后用来检查效果。

用法：python tools/render_ui.py [--width 1180] [--height 800]

用上一个正式版里的数据和图标画一遍，放在 dist/ui，再和改之前的（从 main 分出来的那一刻）逐个像素比，列出变了的图。
不连客户端，用固定的英雄和海克斯。第一次要下载约 60 MB，以后一次 10 秒。要画什么在 ``tools/ui_shots/`` 里。

也可以自己给数据：python tools/render_ui.py <aramhex-data 仓库根目录或数据目录> <输出目录> [--icons 图标目录]
                                          [--tft 云顶缓存目录] [--full] [--against 以前的输出目录]

图标目录由 ``packaging/bundle_data.py --icons`` 生成，不给的话英雄和海克斯只显示名字的第一个字（docs 里的截图就是这样画的）。
云顶缓存目录由 ``grandmaster tft --dir <目录> update`` 生成。
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT / "src"))


def show_latest_version() -> None:
    """从源码运行没有版本号，截图上写最近发布的那个。"""
    from grandmaster import version

    done = subprocess.run(["git", "tag", "--list", "v*", "--sort=-v:refname"], cwd=ROOT, capture_output=True, text=True)
    if tags := done.stdout.split():
        version.app_version = lambda: tags[0][1:]


def parse() -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    ap.add_argument("data", type=Path, nargs="?", help="不给就用上一个正式版里的，再和改之前的比")
    ap.add_argument("out", type=Path, nargs="?", default=ROOT / "dist" / "ui")
    ap.add_argument("--icons", type=Path)
    ap.add_argument("--tft", type=Path)
    ap.add_argument("--width", type=int, default=1180)
    ap.add_argument("--height", type=int, default=800)
    ap.add_argument("--full", action="store_true", help="每页另存一张不截断的长图")
    ap.add_argument("--against", type=Path, help="和以前的一次比，列出变了的图")
    args = ap.parse_args()
    if args.data is None:
        from ui_shots.before import drawn_before, released_data

        args.data, args.full = released_data(), True
        args.icons, args.tft = args.data / "icons", args.data / "tft"
        args.against = args.against or drawn_before(args.data, ["--width", str(args.width), "--height", str(args.height)])
        shutil.rmtree(args.out, ignore_errors=True)  # 上次画的
    args.out.mkdir(parents=True, exist_ok=True)
    return args


def main() -> int:
    args = parse()
    show_latest_version()  # 要在引入界面之前

    from PySide6.QtCore import qInstallMessageHandler
    from PySide6.QtWidgets import QApplication

    from grandmaster.config import app_data_dir
    from ui_shots import aram, ingame, settings, tft
    from ui_shots.compare import compare
    from ui_shots.stage import Stage, prepare

    # 不真的开窗口时，每个窗口都会提示几句「不支持 raise()」，把下面的结果淹没了
    qInstallMessageHandler(lambda _kind, _where, text: None if text.startswith("This plugin does not support") else print(text, file=sys.stderr))
    app, home = QApplication([]), Path(tempfile.mkdtemp())
    prepare(home, args.icons, args.tft)
    settings.made_up_reports(app_data_dir() / "feedback")
    problems: list[str] = []
    for look in ("dark", "light"):
        stage = Stage(app, home, args, look)
        aram.shoot(stage)
        settings.shoot(stage)
        if args.tft:
            tft.shoot(stage)
        if look == "light":
            ingame.shoot(stage)
        problems += stage.problems
        stage.close()
    fonts = stage.theme.fonts
    print(f"字体：{fonts.sans}、{fonts.mono}，中文 {fonts.chinese}")
    for title, lines in (("放不下的文字", problems), *([("和改之前不一样的图", compare(args.against, args.out))] if args.against else [])):
        print(f"{title}：{len(lines)} 处")
        for line in lines:
            print(f"  {line}")
    print(f"已保存到 {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
