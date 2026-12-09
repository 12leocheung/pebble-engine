"""Dark editor theme and typography."""

from __future__ import annotations

import os
import tempfile

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication

from ..textutil import ensure_fonts

__all__ = ["COLORS", "apply_theme", "editor_font", "mono_font"]

COLORS = {
    "bg": "#0f1319",
    "panel": "#161b24",
    "panel_alt": "#1c222d",
    "panel_light": "#232b38",
    "border": "#2a3442",
    "border_light": "#39465a",
    "text": "#dbe4f0",
    "text_dim": "#8b9bb0",
    "text_faint": "#5f6f83",
    "accent": "#5aa9e6",
    "accent_hover": "#74bcf2",
    "accent_press": "#4687bb",
    "purple": "#8b7cf6",
    "green": "#67d391",
    "yellow": "#f2c14e",
    "orange": "#f29e5b",
    "red": "#ef6b73",
    "selection": "#f2c14e",
    "grid_minor": "#1b2230",
    "grid_major": "#26303f",
    "axis_x": "#e2686f",
    "axis_y": "#6fcf86",
    "graph_bg": "#12161e",
    "node_bg": "#1e2531",
    "node_header": "#2a3444",
}


def _family(candidates, fallback):
    families = set(QFontDatabase.families())
    for candidate in candidates:
        if candidate in families:
            return candidate
    return fallback


def editor_font(size: int = 10, weight: int = 400) -> QFont:
    font = QFont(_family(("Segoe UI", "Inter", "Arial", "Noto Sans"), "Sans Serif"))
    font.setPointSizeF(size)
    font.setWeight(QFont.Weight(weight))
    font.setStyleStrategy(QFont.PreferAntialias)
    return font


def mono_font(size: int = 9) -> QFont:
    font = QFont(_family(("Cascadia Mono", "Consolas", "DejaVu Sans Mono", "Courier New"),
                         "Monospace"))
    font.setPointSizeF(size)
    font.setStyleHint(QFont.Monospace)
    return font


STYLESHEET = """
QWidget {
    color: %(text)s;
    font-size: 13px;
}
QMainWindow, QDialog {
    background: %(bg)s;
}
QWidget#CentralContainer, QWidget#DockBody {
    background: %(panel)s;
}
QLabel {
    background: transparent;
}
QLabel#PanelTitle {
    color: %(text_dim)s;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 1px;
    padding: 8px 12px 6px 12px;
    text-transform: uppercase;
}
QLabel#SectionTitle {
    color: %(text)s;
    font-weight: 600;
}
QLabel#Subtle {
    color: %(text_dim)s;
}
QLabel#Accent {
    color: %(accent)s;
}
QToolBar {
    background: %(panel_alt)s;
    border: none;
    border-bottom: 1px solid %(border)s;
    spacing: 3px;
    padding: 5px 8px;
}
QToolBar::separator {
    background: %(border)s;
    width: 1px;
    margin: 5px 6px;
}
QToolButton {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 5px;
    color: %(text)s;
}
QToolButton:hover {
    background: %(panel_light)s;
    border-color: %(border_light)s;
}
QToolButton:pressed, QToolButton:checked {
    background: %(accent_press)s;
    border-color: %(accent)s;
}
QToolButton#PlayButton {
    background: %(green)s;
    border-radius: 6px;
    padding: 5px 14px;
    color: #0d1a12;
    font-weight: 700;
}
QToolButton#PlayButton:hover {
    background: #7ee5a5;
}
QToolButton#StopButton:hover {
    background: #3a2630;
}
QToolButton#CardToggle {
    background: transparent;
    border: none;
    padding: 2px;
}
QToolButton#CardToggle:hover, QToolButton#CardToggle:checked {
    background: transparent;
    border: none;
}
QToolButton::menu-indicator {
    image: none;
    width: 0px;
}
QPushButton {
    background: %(panel_light)s;
    border: 1px solid %(border_light)s;
    border-radius: 6px;
    padding: 6px 14px;
    color: %(text)s;
}
QPushButton:hover {
    background: #2c3646;
    border-color: %(accent)s;
}
QPushButton:pressed {
    background: %(accent_press)s;
}
QPushButton#Primary {
    background: %(accent)s;
    color: #08121c;
    border: 1px solid %(accent_hover)s;
    font-weight: 700;
}
QPushButton#Primary:hover {
    background: %(accent_hover)s;
}
QPushButton#Danger {
    color: %(red)s;
    border-color: #4a2b33;
}
QPushButton#Ghost {
    background: transparent;
    border-color: transparent;
    padding: 3px 6px;
}
QPushButton#Ghost:hover {
    background: %(panel_light)s;
}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {
    background: %(panel_alt)s;
    border: 1px solid %(border)s;
    border-radius: 5px;
    padding: 4px 7px;
    selection-background-color: %(accent_press)s;
    selection-color: #ffffff;
}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus,
QPlainTextEdit:focus, QTextEdit:focus {
    border-color: %(accent)s;
}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {
    color: %(text_faint)s;
    background: #171c25;
}
QComboBox::drop-down {
    border: none;
    width: 18px;
}
QComboBox QAbstractItemView {
    background: %(panel_alt)s;
    border: 1px solid %(border_light)s;
    selection-background-color: %(accent_press)s;
    outline: none;
}
QSpinBox::up-button, QDoubleSpinBox::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button {
    width: 14px;
    background: transparent;
    border: none;
}
QCheckBox {
    spacing: 7px;
}
QCheckBox::indicator {
    width: 15px;
    height: 15px;
    border-radius: 4px;
    border: 1px solid %(border_light)s;
    background: %(panel_alt)s;
}
QCheckBox::indicator:checked {
    background: %(accent)s;
    border-color: %(accent_hover)s;
}
QDockWidget {
    color: %(text_dim)s;
    titlebar-close-icon: none;
    titlebar-normal-icon: none;
}
QDockWidget::title {
    background: %(panel_alt)s;
    padding: 7px 10px;
    border-bottom: 1px solid %(border)s;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 1px;
    text-transform: uppercase;
}
QTreeWidget, QListWidget, QListView, QTreeView, QTableWidget {
    background: %(panel)s;
    border: none;
    outline: none;
    alternate-background-color: %(panel_alt)s;
}
QTreeView::item, QListView::item {
    padding: 4px;
    border-radius: 4px;
}
QTreeView::item:hover, QListView::item:hover {
    background: %(panel_light)s;
}
QTreeView::item:selected, QListView::item:selected {
    background: #2b3a4f;
    color: #ffffff;
}
QTreeView::branch {
    background: transparent;
}
QTreeView::branch:has-children:!has-siblings:closed,
QTreeView::branch:closed:has-children:has-siblings {
    image: url("%(branch_right)s");
}
QTreeView::branch:open:has-children:!has-siblings,
QTreeView::branch:open:has-children:has-siblings {
    image: url("%(branch_down)s");
}
/* The hierarchy draws its own guides and arrows, so it only needs the box. */
QTreeView#HierarchyTree {
    background: %(panel)s;
    border: none;
    outline: none;
    show-decoration-selected: 1;
}
QTreeView#HierarchyTree::item {
    background: %(panel_alt)s;
    border: 1px solid %(border_light)s;
    border-radius: 5px;
    margin: 2px 3px 2px 0;
    padding: 3px 4px;
}
QTreeView#HierarchyTree::item:hover {
    background: %(panel_light)s;
    border-color: %(border_light)s;
}
QTreeView#HierarchyTree::item:selected {
    background: #2b3a4f;
    border-color: %(accent)s;
    color: #ffffff;
}
QHeaderView::section {
    background: %(panel_alt)s;
    color: %(text_dim)s;
    border: none;
    border-bottom: 1px solid %(border)s;
    padding: 6px 8px;
    font-size: 11px;
    font-weight: 600;
}
QTabWidget::pane {
    border: 1px solid %(border)s;
    background: %(bg)s;
}
QTabBar::tab {
    background: %(panel)s;
    color: %(text_dim)s;
    border: 1px solid %(border)s;
    border-bottom: none;
    padding: 7px 18px;
    margin-right: 2px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
}
QTabBar::tab:selected {
    background: %(bg)s;
    color: %(text)s;
    border-top: 2px solid %(accent)s;
}
QTabBar::tab:hover {
    color: %(text)s;
}
QTabBar::close-button {
    subcontrol-position: right;
}
QMenu {
    background: %(panel_alt)s;
    border: 1px solid %(border_light)s;
    padding: 5px;
}
QMenu::item {
    padding: 6px 26px 6px 24px;
    border-radius: 4px;
}
QMenu::item:selected {
    background: %(accent_press)s;
}
QMenu::item:disabled {
    color: %(text_faint)s;
}
QMenu::separator {
    height: 1px;
    background: %(border)s;
    margin: 5px 8px;
}
QMenuBar {
    background: %(panel_alt)s;
    border-bottom: 1px solid %(border)s;
    padding: 2px;
}
QMenuBar::item {
    background: transparent;
    padding: 5px 10px;
    border-radius: 4px;
}
QMenuBar::item:selected {
    background: %(panel_light)s;
}
QStatusBar {
    background: %(panel_alt)s;
    border-top: 1px solid %(border)s;
    color: %(text_dim)s;
    font-size: 11px;
}
QStatusBar::item {
    border: none;
}
QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #34405255;
    min-height: 24px;
    border-radius: 5px;
    margin: 2px;
}
QScrollBar::handle:vertical:hover {
    background: #46536b;
}
QScrollBar:horizontal {
    background: transparent;
    height: 10px;
}
QScrollBar::handle:horizontal {
    background: #34405255;
    min-width: 24px;
    border-radius: 5px;
    margin: 2px;
}
QScrollBar::add-line, QScrollBar::sub-line {
    width: 0;
    height: 0;
}
QScrollBar::add-page, QScrollBar::sub-page {
    background: transparent;
}
QSplitter::handle {
    background: %(border)s;
}
QSplitter::handle:hover {
    background: %(accent)s;
}
QSlider::groove:horizontal {
    height: 4px;
    background: %(border)s;
    border-radius: 2px;
}
QSlider::handle:horizontal {
    background: %(accent)s;
    width: 12px;
    margin: -5px 0;
    border-radius: 6px;
}
QToolTip {
    background: %(panel_light)s;
    color: %(text)s;
    border: 1px solid %(border_light)s;
    padding: 4px 7px;
}
QGroupBox {
    border: 1px solid %(border)s;
    border-radius: 7px;
    margin-top: 16px;
    padding-top: 8px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
    color: %(text_dim)s;
}
QFrame#HSeparator {
    background: %(border)s;
    max-height: 1px;
}
QFrame#Card {
    background: %(panel_alt)s;
    border: 1px solid %(border)s;
    border-radius: 10px;
}
QGraphicsView {
    border: none;
    background: %(graph_bg)s;
}
"""


def _branch_icons() -> dict:
    """Chevron PNGs for the tree's expand/collapse arrows.

    Qt stops drawing its own branch indicator as soon as ``QTreeView::branch``
    is styled, so the arrows are painted here and handed to the stylesheet as
    file paths.  Without them a branch looks like a plain row and nothing in
    the hierarchy appears foldable.
    """
    from .icons import pixmap

    folder = os.path.join(tempfile.gettempdir(), "pebble_editor_branch")
    os.makedirs(folder, exist_ok=True)
    paths = {}
    for name in ("chevron_right", "chevron_down"):
        path = os.path.join(folder, f"{name}.png")
        pixmap(name, COLORS["text_dim"], 14).save(path, "PNG")
        paths["branch_" + name.split("_")[1]] = path.replace("\\", "/")
    return paths


def apply_theme(app: QApplication) -> None:
    ensure_fonts()
    app.setStyle("Fusion")
    app.setFont(editor_font(10))
    palette = QPalette()
    palette.setColor(QPalette.Window, QColor(COLORS["bg"]))
    palette.setColor(QPalette.WindowText, QColor(COLORS["text"]))
    palette.setColor(QPalette.Base, QColor(COLORS["panel_alt"]))
    palette.setColor(QPalette.AlternateBase, QColor(COLORS["panel"]))
    palette.setColor(QPalette.Text, QColor(COLORS["text"]))
    palette.setColor(QPalette.Button, QColor(COLORS["panel_light"]))
    palette.setColor(QPalette.ButtonText, QColor(COLORS["text"]))
    palette.setColor(QPalette.Highlight, QColor(COLORS["accent"]))
    palette.setColor(QPalette.HighlightedText, QColor("#0b1016"))
    palette.setColor(QPalette.ToolTipBase, QColor(COLORS["panel_light"]))
    palette.setColor(QPalette.ToolTipText, QColor(COLORS["text"]))
    palette.setColor(QPalette.PlaceholderText, QColor(COLORS["text_faint"]))
    app.setPalette(palette)
    values = dict(COLORS)
    values.update(_branch_icons())
    app.setStyleSheet(STYLESHEET % values)
