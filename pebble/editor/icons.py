"""Vector icons drawn with QPainter - no external icon assets required."""

from __future__ import annotations

from typing import Dict, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF,
)

from .theme import COLORS

__all__ = ["icon", "pixmap", "editor_logo"]

_CACHE: Dict[Tuple[str, str, int], QIcon] = {}
_PIXMAP_CACHE: Dict[Tuple[str, str, int], QPixmap] = {}


def _pen(painter: QPainter, color: str, width: float = 4.2) -> None:
    pen = QPen(QColor(color))
    pen.setWidthF(width)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)


def _triangle(painter: QPainter, color: str, rect: QRectF) -> None:
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(color))
    path = QPainterPath(QPointF(rect.left() + rect.width() * 0.28, rect.top()))
    path.lineTo(rect.right(), rect.center().y())
    path.lineTo(rect.left() + rect.width() * 0.28, rect.bottom())
    path.closeSubpath()
    painter.drawPath(path)


def _draw_glyph(name: str, painter: QPainter, color: str) -> None:
    painter.setRenderHint(QPainter.Antialiasing, True)
    if name == "play":
        _triangle(painter, color, QRectF(14, 10, 42, 44))
    elif name == "pause":
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(color))
        painter.drawRoundedRect(QRectF(16, 12, 11, 40), 3, 3)
        painter.drawRoundedRect(QRectF(37, 12, 11, 40), 3, 3)
    elif name == "stop":
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(color))
        painter.drawRoundedRect(QRectF(14, 14, 36, 36), 7, 7)
    elif name == "step":
        _triangle(painter, color, QRectF(12, 12, 30, 40))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(color))
        painter.drawRoundedRect(QRectF(44, 12, 8, 40), 3, 3)
    elif name == "record":
        painter.setPen(QPen(QColor(color), 4))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(QRectF(12, 12, 40, 40))
        painter.setBrush(QColor(color))
        painter.drawEllipse(QRectF(24, 24, 16, 16))
    elif name == "cursor":
        _pen(painter, color, 3.6)
        path = QPainterPath(QPointF(20, 8))
        path.lineTo(44, 34)
        path.lineTo(33, 36)
        path.lineTo(40, 52)
        path.lineTo(34, 55)
        path.lineTo(27, 39)
        path.lineTo(20, 47)
        path.closeSubpath()
        painter.setBrush(QColor(color))
        painter.drawPath(path)
    elif name == "move":
        _pen(painter, color, 4)
        painter.drawLine(QPointF(32, 10), QPointF(32, 54))
        painter.drawLine(QPointF(10, 32), QPointF(54, 32))
        painter.setBrush(QColor(color))
        painter.setPen(Qt.NoPen)
        for points in (
            [(32, 6), (26, 16), (38, 16)],
            [(32, 58), (26, 48), (38, 48)],
            [(6, 32), (16, 26), (16, 38)],
            [(58, 32), (48, 26), (48, 38)],
        ):
            painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in points]))
    elif name == "rotate":
        _pen(painter, color, 4.2)
        painter.drawArc(QRectF(12, 14, 40, 40), 40 * 16, 270 * 16)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(color))
        painter.drawPolygon(QPolygonF([QPointF(44, 6), QPointF(58, 20), QPointF(40, 22)]))
    elif name == "scale":
        _pen(painter, color, 3.6)
        painter.drawRect(QRectF(12, 12, 28, 28))
        painter.drawLine(QPointF(34, 34), QPointF(52, 52))
        painter.setBrush(QColor(color))
        painter.setPen(Qt.NoPen)
        painter.drawRect(QRectF(45, 45, 12, 12))
    elif name == "grid":
        _pen(painter, color, 2.4)
        for offset in (20, 32, 44):
            painter.drawLine(QPointF(offset, 10), QPointF(offset, 54))
            painter.drawLine(QPointF(10, offset), QPointF(54, offset))
        painter.drawRect(QRectF(10, 10, 44, 44))
    elif name == "magnet":
        _pen(painter, color, 6)
        path = QPainterPath(QPointF(16, 50))
        path.lineTo(16, 30)
        path.arcTo(QRectF(16, 12, 32, 32), 180, -180)
        path.lineTo(48, 50)
        painter.drawPath(path)
        painter.setPen(QPen(QColor(COLORS["red"]), 6))
        painter.drawLine(QPointF(16, 50), QPointF(16, 42))
        painter.setPen(QPen(QColor(COLORS["accent"]), 6))
        painter.drawLine(QPointF(48, 50), QPointF(48, 42))
    elif name == "save":
        _pen(painter, color, 3.4)
        path = QPainterPath(QPointF(14, 10))
        path.lineTo(44, 10)
        path.lineTo(52, 18)
        path.lineTo(52, 52)
        path.lineTo(12, 52)
        path.lineTo(12, 12)
        path.closeSubpath()
        painter.drawPath(path)
        painter.setBrush(QColor(color))
        painter.setPen(Qt.NoPen)
        painter.drawRect(QRectF(21, 12, 16, 13))
        painter.drawRect(QRectF(20, 33, 24, 18))
    elif name == "folder":
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(color))
        path = QPainterPath(QPointF(10, 18))
        path.lineTo(26, 18)
        path.lineTo(31, 24)
        path.lineTo(54, 24)
        path.lineTo(54, 50)
        path.lineTo(10, 50)
        path.closeSubpath()
        painter.drawPath(path)
    elif name == "folder_open":
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(COLORS["yellow"]))
        path = QPainterPath(QPointF(10, 16))
        path.lineTo(26, 16)
        path.lineTo(31, 22)
        path.lineTo(50, 22)
        path.lineTo(50, 30)
        path.lineTo(16, 30)
        path.lineTo(8, 52)
        path.lineTo(8, 18)
        path.closeSubpath()
        painter.drawPath(path)
        painter.setBrush(QColor(color))
        painter.drawPolygon(QPolygonF([
            QPointF(16, 32), QPointF(58, 32), QPointF(50, 52), QPointF(8, 52),
        ]))
    elif name == "file":
        _pen(painter, color, 3.2)
        path = QPainterPath(QPointF(18, 8))
        path.lineTo(38, 8)
        path.lineTo(48, 20)
        path.lineTo(48, 56)
        path.lineTo(18, 56)
        path.closeSubpath()
        painter.drawPath(path)
        painter.drawLine(QPointF(38, 8), QPointF(38, 20))
        painter.drawLine(QPointF(38, 20), QPointF(48, 20))
        painter.drawLine(QPointF(24, 34), QPointF(42, 34))
        painter.drawLine(QPointF(24, 42), QPointF(42, 42))
    elif name == "image":
        _pen(painter, color, 3.2)
        painter.drawRoundedRect(QRectF(10, 14, 44, 36), 5, 5)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(COLORS["yellow"]))
        painter.drawEllipse(QRectF(18, 20, 9, 9))
        painter.setBrush(QColor(COLORS["green"]))
        painter.drawPolygon(QPolygonF([
            QPointF(16, 46), QPointF(30, 28), QPointF(40, 40),
            QPointF(46, 32), QPointF(54, 46),
        ]))
    elif name == "audio":
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(COLORS["orange"]))
        path = QPainterPath(QPointF(12, 25))
        path.lineTo(22, 25)
        path.lineTo(34, 14)
        path.lineTo(34, 50)
        path.lineTo(22, 39)
        path.lineTo(12, 39)
        path.closeSubpath()
        painter.drawPath(path)
        _pen(painter, color, 3.4)
        painter.drawArc(QRectF(32, 18, 20, 28), -60 * 16, 120 * 16)
        painter.drawArc(QRectF(30, 12, 30, 40), -55 * 16, 110 * 16)
    elif name == "script":
        _pen(painter, color, 3)
        painter.drawRoundedRect(QRectF(12, 8, 40, 48), 6, 6)
        painter.setFont(painter.font())
        _pen(painter, COLORS["yellow"], 3.6)
        painter.drawLine(QPointF(24, 24), QPointF(19, 32))
        painter.drawLine(QPointF(19, 32), QPointF(24, 40))
        painter.drawLine(QPointF(40, 24), QPointF(45, 32))
        painter.drawLine(QPointF(45, 32), QPointF(40, 40))
    elif name == "graph":
        _pen(painter, color, 3)
        painter.drawLine(QPointF(20, 20), QPointF(42, 34))
        painter.drawLine(QPointF(42, 34), QPointF(20, 48))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(COLORS["accent"]))
        painter.drawEllipse(QRectF(10, 12, 16, 16))
        painter.setBrush(QColor(COLORS["purple"]))
        painter.drawEllipse(QRectF(38, 26, 16, 16))
        painter.setBrush(QColor(COLORS["green"]))
        painter.drawEllipse(QRectF(10, 40, 16, 16))
    elif name == "prefab":
        _pen(painter, color, 3)
        painter.drawPolygon(QPolygonF([
            QPointF(32, 8), QPointF(54, 20), QPointF(54, 44),
            QPointF(32, 56), QPointF(10, 44), QPointF(10, 20),
        ]))
        painter.drawLine(QPointF(10, 20), QPointF(32, 32))
        painter.drawLine(QPointF(54, 20), QPointF(32, 32))
        painter.drawLine(QPointF(32, 32), QPointF(32, 56))
    elif name == "scene":
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(color))
        painter.drawRoundedRect(QRectF(10, 14, 44, 36), 6, 6)
        painter.setBrush(QColor(COLORS["panel"]))
        painter.drawRect(QRectF(16, 20, 32, 24))
        painter.setBrush(QColor(COLORS["green"]))
        painter.drawEllipse(QRectF(20, 24, 9, 9))
        painter.setBrush(QColor(COLORS["accent"]))
        painter.drawPolygon(QPolygonF([
            QPointF(20, 42), QPointF(31, 30), QPointF(42, 42),
        ]))
    elif name == "plus":
        _pen(painter, color, 5)
        painter.drawLine(QPointF(32, 14), QPointF(32, 50))
        painter.drawLine(QPointF(14, 32), QPointF(50, 32))
    elif name == "minus":
        _pen(painter, color, 5)
        painter.drawLine(QPointF(14, 32), QPointF(50, 32))
    elif name == "trash":
        _pen(painter, color, 3.4)
        painter.drawRoundedRect(QRectF(18, 18, 28, 34), 5, 5)
        painter.drawLine(QPointF(14, 16), QPointF(50, 16))
        painter.drawLine(QPointF(26, 10), QPointF(38, 10))
        painter.drawLine(QPointF(26, 28), QPointF(26, 44))
        painter.drawLine(QPointF(38, 28), QPointF(38, 44))
    elif name == "eye":
        _pen(painter, color, 3.2)
        path = QPainterPath(QPointF(8, 32))
        path.cubicTo(20, 14, 44, 14, 56, 32)
        path.cubicTo(44, 50, 20, 50, 8, 32)
        painter.drawPath(path)
        painter.setBrush(QColor(color))
        painter.drawEllipse(QRectF(24, 24, 16, 16))
    elif name == "eye_off":
        _pen(painter, COLORS["text_faint"], 3.2)
        path = QPainterPath(QPointF(8, 32))
        path.cubicTo(20, 14, 44, 14, 56, 32)
        path.cubicTo(44, 50, 20, 50, 8, 32)
        painter.drawPath(path)
        painter.drawLine(QPointF(12, 52), QPointF(52, 12))
    elif name == "cube":
        _pen(painter, color, 3.0)
        painter.drawPolygon(QPolygonF([
            QPointF(32, 8), QPointF(54, 21), QPointF(32, 34), QPointF(10, 21),
        ]))
        painter.drawPolyline(QPolygonF([
            QPointF(10, 21), QPointF(10, 43), QPointF(32, 56), QPointF(54, 43),
            QPointF(54, 21),
        ]))
        painter.drawLine(QPointF(32, 34), QPointF(32, 56))
        painter.setPen(Qt.NoPen)
        accent = QColor(COLORS["accent"])
        accent.setAlphaF(0.45)
        painter.setBrush(accent)
        painter.drawPolygon(QPolygonF([
            QPointF(32, 34), QPointF(54, 21), QPointF(54, 43), QPointF(32, 56),
        ]))
    elif name == "camera":
        _pen(painter, color, 3.2)
        painter.drawRoundedRect(QRectF(10, 18, 34, 26), 5, 5)
        painter.setBrush(QColor(COLORS["green"]))
        painter.drawEllipse(QRectF(18, 22, 14, 14))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(color))
        painter.drawPolygon(QPolygonF([
            QPointF(44, 26), QPointF(54, 20), QPointF(54, 42), QPointF(44, 36),
        ]))
    elif name == "sprite":
        _pen(painter, color, 3)
        painter.drawRoundedRect(QRectF(10, 10, 44, 44), 7, 7)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(COLORS["accent"]))
        painter.drawEllipse(QRectF(18, 18, 12, 12))
        painter.setBrush(QColor(COLORS["green"]))
        painter.drawPolygon(QPolygonF([
            QPointF(14, 48), QPointF(30, 28), QPointF(46, 48),
        ]))
    elif name == "text":
        _pen(painter, color, 4)
        painter.drawLine(QPointF(16, 16), QPointF(48, 16))
        painter.drawLine(QPointF(32, 16), QPointF(32, 50))
        painter.drawLine(QPointF(24, 50), QPointF(40, 50))
    elif name == "tilemap":
        _pen(painter, color, 2.6)
        for row in range(3):
            for col in range(3):
                fill = QColor(COLORS["green"] if (row + col) % 2 == 0 else COLORS["panel_light"])
                painter.setPen(Qt.NoPen)
                painter.setBrush(fill)
                painter.drawRect(QRectF(12 + col * 13, 12 + row * 13, 12, 12))
    elif name == "particles":
        painter.setPen(Qt.NoPen)
        for x, y, r, col in (
            (20, 20, 5, COLORS["yellow"]), (36, 16, 3, COLORS["orange"]),
            (30, 32, 6, COLORS["yellow"]), (44, 34, 4, COLORS["orange"]),
            (18, 42, 3, COLORS["accent"]), (40, 48, 5, COLORS["yellow"]),
        ):
            painter.setBrush(QColor(col))
            painter.drawEllipse(QRectF(x, y, r * 2, r * 2))
    elif name == "collider":
        _pen(painter, COLORS["green"], 3)
        painter.drawRect(QRectF(12, 16, 40, 32))
        _pen(painter, COLORS["green"], 2)
        painter.drawLine(QPointF(12, 16), QPointF(20, 8))
        painter.drawLine(QPointF(52, 16), QPointF(58, 10))
    elif name == "rigidbody":
        _pen(painter, color, 3)
        painter.drawRect(QRectF(12, 20, 28, 28))
        painter.setBrush(QColor(COLORS["red"]))
        painter.setPen(Qt.NoPen)
        painter.drawPolygon(QPolygonF([
            QPointF(30, 48), QPointF(40, 10), QPointF(52, 18), QPointF(44, 50),
        ]))
    elif name == "ui":
        _pen(painter, color, 3)
        painter.drawRoundedRect(QRectF(8, 12, 48, 38), 5, 5)
        painter.drawLine(QPointF(8, 22), QPointF(56, 22))
        painter.drawRoundedRect(QRectF(14, 28, 18, 7), 3, 3)
        painter.drawRoundedRect(QRectF(14, 39, 28, 6), 3, 3)
    elif name == "search":
        _pen(painter, color, 4)
        painter.drawEllipse(QRectF(12, 12, 28, 28))
        painter.drawLine(QPointF(37, 37), QPointF(52, 52))
    elif name == "settings":
        _pen(painter, color, 3.4)
        painter.drawEllipse(QRectF(20, 20, 24, 24))
        for angle in range(0, 360, 45):
            import math

            rad = math.radians(angle)
            x1 = 32 + math.cos(rad) * 16
            y1 = 32 + math.sin(rad) * 16
            x2 = 32 + math.cos(rad) * 23
            y2 = 32 + math.sin(rad) * 23
            painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))
    elif name == "undo":
        _pen(painter, color, 4)
        painter.drawArc(QRectF(14, 16, 36, 32), 20 * 16, 250 * 16)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(color))
        painter.drawPolygon(QPolygonF([
            QPointF(10, 20), QPointF(26, 14), QPointF(24, 30),
        ]))
    elif name == "redo":
        _pen(painter, color, 4)
        painter.drawArc(QRectF(14, 16, 36, 32), -90 * 16, 250 * 16)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(color))
        painter.drawPolygon(QPolygonF([
            QPointF(54, 20), QPointF(38, 14), QPointF(40, 30),
        ]))
    elif name == "duplicate":
        _pen(painter, color, 3)
        painter.drawRoundedRect(QRectF(10, 10, 30, 30), 4, 4)
        painter.setBrush(QColor(COLORS["panel"]))
        painter.drawRoundedRect(QRectF(24, 24, 30, 30), 4, 4)
    elif name == "close":
        _pen(painter, color, 5)
        painter.drawLine(QPointF(18, 18), QPointF(46, 46))
        painter.drawLine(QPointF(46, 18), QPointF(18, 46))
    elif name == "chevron_down":
        _pen(painter, color, 4)
        painter.drawLine(QPointF(18, 26), QPointF(32, 40))
        painter.drawLine(QPointF(46, 26), QPointF(32, 40))
    elif name == "chevron_right":
        _pen(painter, color, 4)
        painter.drawLine(QPointF(26, 18), QPointF(40, 32))
        painter.drawLine(QPointF(26, 46), QPointF(40, 32))
    elif name == "home":
        _pen(painter, color, 3.6)
        painter.drawPolygon(QPolygonF([
            QPointF(32, 10), QPointF(54, 30), QPointF(10, 30),
        ]))
        painter.drawRect(QRectF(18, 30, 28, 22))
    elif name == "warning":
        _pen(painter, COLORS["yellow"], 3.6)
        painter.drawPolygon(QPolygonF([
            QPointF(32, 10), QPointF(56, 52), QPointF(8, 52),
        ]))
        painter.drawLine(QPointF(32, 24), QPointF(32, 38))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(COLORS["yellow"]))
        painter.drawEllipse(QRectF(29.5, 42, 5, 5))
    elif name == "info":
        _pen(painter, COLORS["accent"], 3.4)
        painter.drawEllipse(QRectF(12, 12, 40, 40))
        painter.drawLine(QPointF(32, 28), QPointF(32, 43))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(COLORS["accent"]))
        painter.drawEllipse(QRectF(29.5, 19, 5, 5))
    elif name == "external":
        _pen(painter, color, 3.4)
        painter.drawRoundedRect(QRectF(12, 20, 30, 30), 4, 4)
        painter.drawLine(QPointF(32, 32), QPointF(52, 12))
        painter.drawLine(QPointF(40, 12), QPointF(54, 12))
        painter.drawLine(QPointF(54, 12), QPointF(54, 26))
    else:
        # Fallback: rounded square with initial letter.
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(COLORS["panel_light"]))
        painter.drawRoundedRect(QRectF(10, 10, 44, 44), 10, 10)
        painter.setPen(QColor(color))
        painter.setFont(painter.font())
        painter.drawText(QRectF(10, 10, 44, 44), Qt.AlignCenter, name[:1].upper())


def pixmap(name: str, color: str = None, size: int = 64) -> QPixmap:
    color = color or COLORS["text"]
    key = (name, color, size)
    cached = _PIXMAP_CACHE.get(key)
    if cached is not None:
        return cached
    result = QPixmap(size, size)
    result.fill(Qt.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.scale(size / 64.0, size / 64.0)
    _draw_glyph(name, painter, color)
    painter.end()
    _PIXMAP_CACHE[key] = result
    return result


def icon(name: str, color: str = None, size: int = 64) -> QIcon:
    color = color or COLORS["text"]
    key = (name, color, size)
    cached = _CACHE.get(key)
    if cached is not None:
        return cached
    result = QIcon(pixmap(name, color, size))
    _CACHE[key] = result
    return result


# The mark is designed on a 128-unit grid. These are the only coordinates the
# three renderers (this painter, web/favicon.svg and tools/make_icon.py) share,
# so keep them in step.
_LOGO_STONE = (
    (32, 39), (47, 28), (79, 26), (98, 36), (102, 58),
    (95, 79), (73, 96), (42, 94), (26, 75), (26, 51),
)
_LOGO_CRACK = ((81, 22), (61, 48), (71, 60), (57, 84), (62, 102))


def editor_logo(size: int = 128) -> QPixmap:
    """The Pebble mark: a white stone split by a fracture on a black badge.

    Black and white only. The dark badge keeps the mark readable on a light
    browser tab, and the white stone keeps it readable on the dark editor
    chrome.
    """
    result = QPixmap(size, size)
    result.fill(Qt.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.scale(size / 128.0, size / 128.0)

    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#000000"))
    painter.drawRoundedRect(QRectF(6, 6, 116, 116), 30, 30)

    stone = QPainterPath(QPointF(*_LOGO_STONE[0]))
    for point in _LOGO_STONE[1:]:
        stone.lineTo(QPointF(*point))
    stone.closeSubpath()
    painter.setBrush(QColor("#ffffff"))
    painter.drawPath(stone)

    # The fracture is painted in the badge colour, so it reads as a split stone.
    crack = QPainterPath(QPointF(*_LOGO_CRACK[0]))
    for point in _LOGO_CRACK[1:]:
        crack.lineTo(QPointF(*point))
    pen = QPen(QColor("#000000"), 7)
    pen.setJoinStyle(Qt.MiterJoin)
    pen.setCapStyle(Qt.FlatCap)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)
    painter.drawPath(crack)
    painter.end()
    return result
