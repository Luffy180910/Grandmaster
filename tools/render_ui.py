"""把每个页面和游戏内面板渲染成图片，改界面后用来检查效果。

用法：python tools/render_ui.py <aramhex-data 仓库根目录或数据目录> <输出目录> [--icons 图标目录] [--width 1180]

不连客户端、不联网，用固定的英雄和海克斯。图标目录由 ``packaging/bundle_data.py --icons`` 生成；
不给的话英雄和海克斯只显示名字的第一个字。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


def data_dir_of(path: Path) -> Path:
    latest = path / "latest.json"
    return path / json.loads(latest.read_text(encoding="utf-8-sig"))["path"] if latest.exists() else path


def cramped(root, theme, where: str) -> list[str]:
    """找出放不下的文字：单行标签和按钮的文字比控件宽、换行标签的高度不够、排行里的名字要省略。"""
    from PySide6.QtCore import QRect, Qt
    from PySide6.QtGui import QFontMetrics
    from PySide6.QtWidgets import QLabel, QPushButton, QScrollArea

    from hexaram.ui.widgets.augments import RankList
    from hexaram.ui.widgets.basic import ElidedLabel

    out = []
    for area in root.findChildren(QScrollArea):
        if area.isVisible() and area.widget().width() > area.viewport().width() + 1:
            out.append(f"{where}：页面比窗口宽 {area.widget().width() - area.viewport().width()} 像素，右边会被切掉")
    for lb in root.findChildren(QLabel):
        if not lb.isVisible() or not lb.text() or isinstance(lb, ElidedLabel) or "<" in lb.text():
            continue
        fm = QFontMetrics(lb.font())
        if lb.wordWrap():
            need = fm.boundingRect(QRect(0, 0, lb.width(), 9999), Qt.TextWordWrap, lb.text()).height()
            if need > lb.height() + 2:
                out.append(f"{where}：文字高 {need}，只有 {lb.height()}：{lb.text()[:30]}")
        elif max(fm.horizontalAdvance(x) for x in lb.text().split("\n")) > lb.width() + 1:
            out.append(f"{where}：文字比标签宽：{lb.text()[:30]}")
    for b in root.findChildren(QPushButton):
        if b.isVisible() and b.sizeHint().width() > b.width() + 1:
            out.append(f"{where}：按钮文字放不下：{b.text()}")
    for r in root.findChildren(RankList):
        if r.isVisible():
            room = r._columns()["name"].width() - 40
            fm = QFontMetrics(theme.font("ui", 14))
            out += [f"{where}：排行里的名字要省略：{s.augment.name}" for s, _ in r.rows
                    if fm.horizontalAdvance(s.augment.name) > room]
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("data", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--icons", type=Path)
    ap.add_argument("--width", type=int, default=1180)
    ap.add_argument("--height", type=int, default=800)
    ap.add_argument("--full", action="store_true", help="每页另存一张不截断的长图")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtWidgets import QApplication

    from hexaram.config import Settings
    from hexaram.engine import build_advice
    from hexaram.game.lcu import ChampSelectState
    from hexaram.game.live import LiveState
    from hexaram.geometry import Box, Rect
    from hexaram.services.controller import Controller
    from hexaram.services.models import ClientSnapshot
    from hexaram.system.windows import WindowInfo
    from hexaram.ui import window as mw
    from hexaram.ui.icons import IconCache
    from hexaram.ui.ingame.hud import HudManager
    from hexaram.ui.ingame.overlay import AugmentOverlay
    from hexaram.ui.theme import Theme
    from hexaram.vision.matcher import DetectedCard

    IconCache._request = lambda self, url: None  # 不联网
    app = QApplication([])
    tmp = Path(tempfile.mkdtemp())
    mw.app_data_dir = lambda: tmp
    mw.bundled_icons_dir = lambda: args.icons

    def settle(sec: float = 0.05) -> None:
        end = time.time() + sec
        while time.time() < end:
            app.processEvents()

    problems: list[str] = []
    for mode in ("dark", "light"):
        s = Settings(data_dir=str(tmp / "d"), auto_update_data=False, auto_update_app=False, ocr_backend="none",
                     appearance=mode)
        s.save = lambda *a, **k: None
        theme = Theme.create(s.accent, mode)
        theme.apply(app)
        c = Controller(s)
        overlay = AugmentOverlay(theme=theme)
        w = mw.MainWindow(c, overlay, theme)
        c.data.load(data_dir_of(args.data))
        end = time.time() + 15
        while c.data.band_gaps is None and time.time() < end:
            settle(0.02)
        ds = c.dataset

        def cid(name: str, ds=ds) -> int:
            return ds.champion_by_name(name).id

        def shot(name: str, page: int, w=w, mode=mode) -> None:
            w.show_page(page)
            settle()
            w.grab().save(str(args.out / f"{mode}-{name}.png"))
            if mode == "dark":
                problems.extend(cramped(w, theme, name))
            if args.full:
                w.stack.widget(page).widget().grab().save(str(args.out / f"{mode}-{name}-full.png"))

        w.resize(args.width, args.height)
        w.show()
        shot("1-heroes", 0)
        shot("2-augments-empty", 1)
        # 选人
        cs = ChampSelectState(0, cid("盖伦"), (cid("金克丝"), cid("拉克丝"), cid("锤石")),
                              (cid("墨菲特"), cid("亚索")), True, 1)
        c.game.apply(ClientSnapshot(lcu_connected=True, phase="ChampSelect", queue_id=2400, champ_select=cs))
        shot("3-champ-select", 0)
        hud = HudManager(c, theme, w.icons, window_finder=lambda _c: WindowInfo(Rect(0, 0, 1600, 900), True))
        hud.champ.set_advice(c.data.advisor.advise(cs.my_champion_id, cs.bench_champion_ids, cs.teammate_champion_ids,
                                              rerolls_remaining=1))
        # 游戏中
        live = LiveState("KIWI", 600.0, "盖伦", "", 11, (), False, ("拉克丝", "安妮", "辛德拉", "金克丝", "墨菲特"))
        c.game.apply(ClientSnapshot(lcu_connected=True, phase="InProgress", queue_id=2400, live=live))
        c.set_champion(cid("盖伦"))
        ids = [ds.augment_by_name(n).id for n in ("装甲冲击", "高压锅", "尖端发明家")]
        boxes = [Box(300 + k * 520, 380, 200, 34) for k in range(3)]
        c.handle_cards([DetectedCard(a, "", 100, b, "") for a, b in zip(ids, boxes)], Rect(0, 0, 1920, 1080))
        c.mark_owned(ids[0])
        w.augments.refresh_owned()
        shot("4-augments", 1)
        shot("5-build", 2)
        shot("6-settings", 3)

        if mode == "dark":  # 游戏内的提示始终是深色，只出一份
            hud.build.set_advice(build_advice(ds, cid("盖伦"), (ids[0],), (3046,), c.data.model, enemy_ids=c.enemy_ids()), "盖伦")
            for name, panel in (("hud-champ", hud.champ), ("hud-build", hud.build), ("hud-overlay", overlay)):
                if panel is not overlay:
                    panel.adjustSize()
                    panel.show()
                    problems.extend(cramped(panel, theme, name))
                settle()
                size = panel.size()
                img = QImage(size.width() + 40, size.height() + 40, QImage.Format_RGB32)
                img.fill(QColor("#35506B"))
                p = QPainter(img)
                p.drawPixmap(20, 20, panel.grab())
                p.end()
                if panel is overlay:
                    img = img.copy(200, 0, 1560, 640)
                img.save(str(args.out / f"{name}.png"))
        hud.close()
        c.shutdown()
        w.close()
        w.deleteLater()
        settle()
    print(f"字体：标题 {theme.fonts.kai}，正文 {theme.fonts.ui}，数字 {theme.fonts.num}")
    print(f"放不下的文字：{len(problems)} 处")
    for line in problems:
        print(f"  {line}")
    print(f"已保存到 {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
