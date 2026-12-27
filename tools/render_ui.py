"""把每个页面和游戏内面板渲染成图片，改界面后用来检查效果。

用法：python tools/render_ui.py <aramhex-data 仓库根目录或数据目录> <输出目录> [--icons 图标目录] [--width 1180]
                               [--tft 云顶缓存目录] [--against 以前的输出目录]

不连客户端、不联网，用固定的英雄和海克斯。图标目录由 ``packaging/bundle_data.py --icons`` 生成；
不给的话英雄和海克斯只显示名字的第一个字。云顶缓存目录由 ``grandmaster tft --dir <目录> update`` 生成。
给了 ``--against`` 就和那次的图逐个像素比，列出变了的。要画什么在 ``tools/ui_shots/`` 里。
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


def show_latest_version() -> None:
    """从源码运行没有版本号，截图上写最近发布的那个。"""
    from grandmaster import version

    done = subprocess.run(["git", "tag", "--list", "v*", "--sort=-v:refname"], cwd=Path(__file__).parent, capture_output=True, text=True)
    if tags := done.stdout.split():
        version.app_version = lambda: tags[0][1:]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("data", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--icons", type=Path)
    ap.add_argument("--tft", type=Path)
    ap.add_argument("--width", type=int, default=1180)
    ap.add_argument("--height", type=int, default=800)
    ap.add_argument("--full", action="store_true", help="每页另存一张不截断的长图")
    ap.add_argument("--against", type=Path, help="和以前的一次比，列出变了的图")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    show_latest_version()  # 要在引入界面之前

    from PySide6.QtWidgets import QApplication
    from ui_shots import aram, ingame, tft
    from ui_shots.compare import compare
    from ui_shots.stage import Stage, prepare

    app, home = QApplication([]), Path(tempfile.mkdtemp())
    prepare(home, args.icons, args.tft)
    problems: list[str] = []
    for look in ("dark", "light"):
        stage = Stage(app, home, args, look)
        aram.shoot(stage)
        settings = stage.window.settings_page
        settings.chat.enabled.setChecked(True)
        stage.shot("6-settings-chat", settings)
        settings.chat.enabled.setChecked(False)
        for key in settings.groups:
            settings.show_group(key)
            stage.shot(f"6-settings-{key}", settings)
        if args.tft:
            tft.shoot(stage)
        if look == "light":
            ingame.shoot(stage)
        problems += stage.problems
        stage.close()
    fonts = stage.theme.fonts
    print(f"字体：{fonts.sans}、{fonts.mono}，中文 {fonts.chinese}")
    for title, lines in (("放不下的文字", problems), *([("和以前不一样的图", compare(args.against, args.out))] if args.against else [])):
        print(f"{title}：{len(lines)} 处")
        for line in lines:
            print(f"  {line}")
    print(f"已保存到 {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
