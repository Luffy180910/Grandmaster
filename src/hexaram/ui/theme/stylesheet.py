"""整个程序的 Qt 样式表。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtGui import QColor

from hexaram.ui.theme.assets import ASSETS

if TYPE_CHECKING:
    from hexaram.ui.theme.theme import Theme


def stylesheet(theme: Theme) -> str:
    p = theme.palette
    chevron = (ASSETS / ("chevron-light.svg" if theme.mode == "light" else "chevron.svg")).as_posix()
    c = QColor(p.accent)
    soft = f"rgba({c.red()},{c.green()},{c.blue()},{40 if theme.mode == 'dark' else 28})"
    hover = QColor(p.accent).lighter(110).name() if theme.mode == "dark" else QColor(p.accent).darker(112).name()
    return f"""
QWidget {{ color: {p.chalk}; }}
QMainWindow, #page, #stage {{ background: {p.ink}; }}
#rail {{ background: {p.deck}; }}
QLabel {{ background: transparent; }}
QLabel[role="title"] {{ font-size: 20px; font-weight: 600; }}
QLabel[role="muted"] {{ color: {p.fog}; }}
QLabel[role="faint"] {{ color: {p.dim}; font-size: 12px; }}
QLabel[role="section"] {{ color: {p.chalk}; font-size: 15px; font-weight: 600; }}
QLabel a {{ color: {p.accent}; }}

QFrame#card {{ background: {p.panel}; border: 1px solid {p.panel}; border-radius: 12px; }}
QFrame#card[best="true"] {{ border: 1px solid {theme.color("brass").name()}; }}
QFrame#chip {{ background: {p.panel}; border-radius: 8px; }}
QFrame#comp[open="true"] {{ background: {p.panel}; border-radius: 12px; }}
QFrame#comp QFrame#rule {{ background: {p.line if theme.mode == "dark" else p.hair}; }}
QFrame#empty {{ border: none; }}
QFrame#rule {{ background: {p.hair}; max-height: 1px; min-height: 1px; border: none; }}

QPushButton {{
background: {p.panel}; border: 1px solid {p.line}; border-radius: 8px;
padding: 7px 14px; color: {p.chalk};
}}
QPushButton:hover {{ border-color: {p.accent}; color: {p.accent}; }}
QPushButton:pressed {{ background: {soft}; }}
QPushButton:focus {{ border-color: {p.accent}; }}
QPushButton:disabled {{ color: {p.dim}; border-color: {p.hair}; }}
QPushButton[kind="primary"] {{ background: {p.accent}; color: {theme.on_accent()}; border: 1px solid {p.accent}; font-weight: 600; }}
QPushButton[kind="primary"]:hover {{ background: {hover}; border-color: {hover}; color: {theme.on_accent()}; }}
QPushButton[kind="link"] {{ background: transparent; border: none; color: {p.fog}; padding: 3px 0px; text-align: left; }}
QPushButton[kind="link"]:hover, QPushButton[kind="link"]:focus {{ color: {p.accent}; }}
QPushButton[kind="version"] {{ background: transparent; border: none; color: {p.dim}; font-size: 12px; padding: 3px 0px; text-align: left; }}
QPushButton[kind="version"][alert="true"] {{ color: {p.down}; }}
QPushButton[kind="version"]:hover, QPushButton[kind="version"]:focus {{ color: {p.accent}; }}
QPushButton[kind="seg"] {{ background: transparent; border: none; border-radius: 7px; padding: 5px 14px; color: {p.fog}; }}
QPushButton[kind="seg"]:hover {{ color: {p.chalk}; }}
QPushButton[kind="seg"]:focus {{ color: {p.accent}; }}
QPushButton[kind="seg"]:checked {{ background: {soft}; color: {p.accent}; font-weight: 600; }}

#track {{ background: {p.hair if theme.mode == "light" else p.ink}; border-radius: 10px; }}
QPushButton[kind="track"] {{ background: transparent; border: none; border-radius: 8px; padding: 7px 0px; color: {p.fog}; font-size: 14px; }}
QPushButton[kind="track"]:hover {{ color: {p.chalk}; }}
QPushButton[kind="track"]:focus {{ color: {p.accent}; }}
QPushButton[kind="track"]:checked {{ background: {p.panel}; color: {p.accent}; font-weight: 600; }}

QLineEdit, QPlainTextEdit, QComboBox, QDoubleSpinBox {{
background: {p.panel}; border: 1px solid {p.hair}; border-radius: 8px;
padding: 7px 12px; selection-background-color: {p.accent}; selection-color: {theme.on_accent()};
}}
QLineEdit:hover, QPlainTextEdit:hover, QComboBox:hover, QDoubleSpinBox:hover {{ border-color: {p.line}; }}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QDoubleSpinBox:focus {{ border-color: {p.accent}; }}
QComboBox QLineEdit {{ border: none; padding: 0; background: transparent; }}
QComboBox::drop-down {{ border: none; width: 28px; }}
QComboBox::down-arrow {{ image: url("{chevron}"); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{
background: {p.panel}; border: 1px solid {p.line}; padding: 4px;
selection-background-color: {soft}; selection-color: {p.chalk}; outline: none;
}}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p.line}; border-radius: 3px; min-height: 36px; }}
QScrollBar::handle:vertical:hover {{ background: {p.dim}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; }}
QScrollBar:horizontal {{ height: 0px; }}
QScrollArea {{ background: transparent; border: none; }}
QToolTip {{ background: {p.panel}; color: {p.chalk}; border: 1px solid {p.line}; padding: 6px; }}
"""
