"""Console panel plus a stdout/stderr bridge for script output."""

from __future__ import annotations

import html
import sys
from typing import Optional

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QTextCursor
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

from .theme import COLORS, editor_font, mono_font

__all__ = ["ConsolePanel", "StdoutBridge"]

_LEVEL_COLORS = {
    "info": COLORS["text"],
    "warn": COLORS["yellow"],
    "error": COLORS["red"],
    "action": COLORS["accent"],
    "dim": COLORS["text_faint"],
}


class ConsolePanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DockBody")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(10, 4, 8, 4)
        header_layout.addStretch(1)
        self.filter_combo = QComboBox()
        self.filter_combo.addItems(["All messages", "Warnings & errors"])
        self.filter_combo.currentIndexChanged.connect(self._refresh)
        self.filter_combo.setFixedWidth(150)
        header_layout.addWidget(self.filter_combo)
        clear = QPushButton("Clear")
        clear.setObjectName("Ghost")
        clear.clicked.connect(self.clear)
        header_layout.addWidget(clear)
        layout.addWidget(header)

        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setFont(mono_font(9))
        self.text.setMaximumBlockCount(2000)
        self.text.setPlaceholderText("Messages and script output appear here.")
        layout.addWidget(self.text, 1)

        self._entries: list = []
        self.log("dim", "Pebble is ready.")

    def log(self, level: str, message: str) -> None:
        self._entries.append((level, str(message)))
        if len(self._entries) > 1500:
            self._entries = self._entries[-1500:]
        self._append(level, str(message))

    def _append(self, level: str, message: str) -> None:
        if self.filter_combo.currentIndex() == 1 and level not in ("warn", "error"):
            return
        color = _LEVEL_COLORS.get(level, COLORS["text"])
        safe = html.escape(message).replace("\n", "<br>")
        prefix = {
            "error": "<b>Error</b>  ",
            "warn": "<b>Warning</b>  ",
            "action": "",
        }.get(level, "")
        self.text.appendHtml(f'<span style="color:{color}">{prefix}{safe}</span>')
        scrollbar = self.text.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def _refresh(self) -> None:
        self.text.clear()
        for level, message in self._entries:
            self._append(level, message)

    def clear(self) -> None:
        self._entries.clear()
        self.text.clear()

    def messages(self):
        return list(self._entries)


class StdoutBridge(QObject):
    text_written = Signal(str, str)

    def __init__(self, level: str = "info"):
        super().__init__()
        self.level = level
        self._buffer = ""

    def write(self, text: str) -> int:
        if not text:
            return 0
        self._buffer += text
        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            if line.strip():
                self.text_written.emit(self.level, line)
        return len(text)

    def flush(self) -> None:
        if self._buffer.strip():
            self.text_written.emit(self.level, self._buffer)
            self._buffer = ""
