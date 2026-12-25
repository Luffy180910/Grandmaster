"""整个程序的 Qt 样式表。

全部直角，没有投影和底色块；控件只有墨和纸，强调色不出现在这里。圆角、阴影、行高这些网页才有的，
要么用不到（设计里就是直角），要么由控件自己画。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from grandmaster.ui.theme.assets import ASSETS
from grandmaster.ui.theme.fonts import css

if TYPE_CHECKING:
    from grandmaster.ui.theme.theme import Theme

# 标签的 role → (字体样式, 颜色)
LABELS = {
    "title": ("article-title", "ink"),
    "quiet-title": ("feature-title", "ink-2"),  # 还没有结论时
    "feature": ("feature-title", "ink"),
    "wordmark": ("wordmark", "ink"),
    "section": ("section-label", "ink"),
    "lead": ("lead", "ink-2"),
    "strong": ("strong", "ink"),
    "muted": ("cell", "ink-2"),
    "faint": ("note", "fig-cap-ink"),
    "chrome": ("chrome", "fig-cap-ink"),
    "data": ("data", "ink"),
}


def stylesheet(theme: Theme) -> str:
    c, fonts = theme.css, theme.fonts
    icons = {name: (ASSETS / f"{name}-{theme.mode}.svg").as_posix() for name in ("chevron", "clear")}
    labels = "\n".join(f'QLabel[role="{role}"] {{ {css(fonts, style)} color: {c(color)}; }}'
                       for role, (style, color) in LABELS.items())
    return f"""
QWidget {{ color: {c("ink")}; }}
QMainWindow, #page, #stage, #rail {{ background: {c("bg")}; }}
#rail {{ border-right: 1px solid {c("line-soft")}; }}
QLabel {{ background: transparent; }}
{labels}

QPushButton {{
{css(fonts, "cell")} background: transparent; color: {c("ink")};
border: 1px solid {c("ink-3")}; border-radius: 0; padding: 7px 15px; min-height: 20px; max-height: 20px;
}}
QPushButton:hover {{ border-color: {c("ink")}; }}
QPushButton:focus {{ border: 2px solid {c("ink")}; padding: 6px 14px; outline: none; }}
QPushButton:pressed {{ background: {c("hover-row")}; }}
QPushButton:disabled {{ color: {c("ink-4")}; border-color: {c("line")}; }}
QPushButton[kind="primary"] {{ background: {c("invert")}; color: {c("bg")}; border: none; margin: 2px; padding: 8px 16px; }}
QPushButton[kind="primary"]:hover, QPushButton[kind="primary"]:focus {{ border: none; margin: 0; padding: 10px 18px; }}
QPushButton[kind="primary"]:disabled {{ background: {c("ink-4")}; }}
QPushButton[kind="link"], QPushButton[kind="version"], QPushButton[kind="tab"] {{
background: transparent; border: none; min-height: 0; max-height: 40px; text-align: left;
}}
QPushButton[kind="link"]:focus, QPushButton[kind="version"]:focus, QPushButton[kind="tab"]:focus {{
border: none; outline: 1px solid {c("ink")};
}}
QPushButton[kind="link"] {{ color: {c("ink-2")}; padding: 3px 0; }}
QPushButton[kind="link"]:hover, QPushButton[kind="link"]:focus {{ color: {c("ink")}; padding: 3px 0; }}
QPushButton[kind="version"] {{ {css(fonts, "fig-meta")} color: {c("fig-cap-ink")}; padding: 3px 0; }}
QPushButton[kind="version"][alert="true"] {{ color: {c("diff-del")}; }}
QPushButton[kind="version"]:hover, QPushButton[kind="version"]:focus {{ color: {c("ink")}; padding: 3px 0; }}
QPushButton[kind="tab"] {{ {css(fonts, "chrome")} color: {c("fig-cap-ink")}; padding: 4px 0; }}
QPushButton[kind="tab"][large="true"] {{ {css(fonts, "section-label")} }}
QPushButton[kind="tab"]:hover, QPushButton[kind="tab"]:focus {{ color: {c("ink-2")}; padding: 4px 0; }}
QPushButton[kind="tab"]:checked {{ color: {c("ink")}; }}
QPushButton[kind="tab"]:disabled {{ color: {c("ink-4")}; }}

QLineEdit, QDoubleSpinBox, QComboBox:editable {{
background: transparent; border: none; border-bottom: 1px solid {c("ink-3")}; border-radius: 0; padding: 7px 0;
selection-background-color: {c("tile")}; selection-color: {c("tile-ink")};
}}
QLineEdit:hover, QDoubleSpinBox:hover, QComboBox:editable:hover {{ border-bottom-color: {c("ink")}; }}
QLineEdit:focus, QDoubleSpinBox:focus, QComboBox:editable:focus {{ border-bottom: 2px solid {c("ink")}; padding-bottom: 6px; }}
QLineEdit {{ lineedit-clear-button-icon: url("{icons["clear"]}"); }}
QPlainTextEdit {{
background: transparent; border: 1px solid {c("ink-3")}; border-radius: 0; padding: 8px 10px;
selection-background-color: {c("tile")}; selection-color: {c("tile-ink")};
}}
QPlainTextEdit:hover, QPlainTextEdit:focus {{ border-color: {c("ink")}; }}
QComboBox {{
background: transparent; border: 1px solid {c("ink-3")}; border-radius: 0; padding: 7px 0 7px 12px; min-height: 20px; max-height: 20px;
}}
QComboBox:hover, QComboBox:focus {{ border-color: {c("ink")}; }}
QComboBox:disabled {{ color: {c("ink-4")}; border-color: {c("line")}; }}
QComboBox QLineEdit, QComboBox QLineEdit:focus {{ border: none; padding: 0; }}
QComboBox::drop-down {{ border: none; width: 32px; }}
QComboBox::down-arrow {{ image: url("{icons["chevron"]}"); width: 16px; height: 16px; }}

QListView, QMenu, QComboBoxPrivateContainer {{
background: {c("panel-2")}; border: 1px solid {c("line-soft")}; border-radius: 0; outline: none;
}}
QMenu {{ padding: 8px; }}
QComboBoxPrivateContainer QListView {{ border: none; padding: 8px; }}
QListView::item, QMenu::item {{ color: {c("ink")}; padding: 6px 12px; min-height: 20px; border: none; }}
QListView::item:hover, QListView::item:selected, QMenu::item:selected {{ background: {c("hover-row")}; color: {c("ink")}; }}
QMenu::item:disabled {{ color: {c("ink-4")}; }}
QMenu::separator {{ background: {c("line-soft")}; height: 1px; margin: 6px 0; }}

QScrollArea {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {c("line")}; border-radius: 0; min-height: 36px; }}
QScrollBar::handle:vertical:hover {{ background: {c("ink-3")}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; }}
QScrollBar:horizontal {{ height: 0px; }}
QToolTip {{ {css(fonts, "note")} background: {c("panel-2")}; color: {c("ink")}; border: 1px solid {c("line")}; padding: 8px 10px; }}
"""
