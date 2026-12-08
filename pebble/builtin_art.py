"""Procedurally generated art and audio for new projects.

Every new Pebble project ships with a small, consistent asset pack so the
templates look like real games immediately and beginners never face an empty
asset folder.  All images are painted with QPainter at import time.
"""

from __future__ import annotations

import math
import os
import struct
import wave
from typing import Dict

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient,
)

__all__ = ["write_art_pack", "write_audio_pack"]


def _image(width: int, height: int) -> QImage:
    image = QImage(width, height, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    return image


def _painter(image: QImage) -> QPainter:
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
    return painter


def _save(image: QImage, path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    image.save(path, "PNG")


# ---------------------------------------------------------------------------
# Sprites
# ---------------------------------------------------------------------------

def _player() -> QImage:
    image = _image(64, 64)
    painter = _painter(image)
    # Shadow
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(0, 0, 0, 55))
    painter.drawEllipse(QRectF(14, 54, 36, 8))
    # Body
    gradient = QLinearGradient(0, 8, 0, 58)
    gradient.setColorAt(0.0, QColor("#8ee6ff"))
    gradient.setColorAt(1.0, QColor("#3aa6d8"))
    painter.setBrush(gradient)
    painter.drawRoundedRect(QRectF(14, 10, 36, 42), 12, 12)
    # Visor
    painter.setBrush(QColor("#12202e"))
    painter.drawRoundedRect(QRectF(18, 18, 28, 16), 7, 7)
    painter.setBrush(QColor("#d8fbff"))
    painter.drawEllipse(QRectF(24, 23, 6, 6))
    painter.drawEllipse(QRectF(34, 23, 6, 6))
    # Scarf
    painter.setBrush(QColor("#ff7a59"))
    painter.drawRoundedRect(QRectF(14, 38, 36, 7), 3, 3)
    path = QPainterPath(QPointF(46, 41))
    path.lineTo(58, 36)
    path.lineTo(54, 47)
    path.closeSubpath()
    painter.drawPath(path)
    # Feet
    painter.setBrush(QColor("#2b5f7a"))
    painter.drawRoundedRect(QRectF(18, 49, 12, 7), 3, 3)
    painter.drawRoundedRect(QRectF(34, 49, 12, 7), 3, 3)
    painter.end()
    return image


def _coin() -> QImage:
    image = _image(32, 32)
    painter = _painter(image)
    gradient = QRadialGradient(12, 10, 18)
    gradient.setColorAt(0.0, QColor("#fff3b0"))
    gradient.setColorAt(0.5, QColor("#ffcc44"))
    gradient.setColorAt(1.0, QColor("#d68b00"))
    painter.setPen(QPen(QColor("#a86a00"), 2))
    painter.setBrush(gradient)
    painter.drawEllipse(QRectF(3, 3, 26, 26))
    painter.setPen(QPen(QColor("#ffe89a"), 2))
    painter.drawArc(QRectF(8, 8, 16, 16), 40 * 16, 220 * 16)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(255, 255, 255, 120))
    painter.drawEllipse(QRectF(9, 7, 5, 4))
    painter.end()
    return image


def _ground() -> QImage:
    image = _image(64, 64)
    painter = _painter(image)
    painter.setPen(Qt.NoPen)
    base = QLinearGradient(0, 0, 0, 64)
    base.setColorAt(0.0, QColor("#6b4630"))
    base.setColorAt(1.0, QColor("#3d2719"))
    painter.setBrush(base)
    painter.drawRect(QRectF(0, 0, 64, 64))
    # Grass cap
    cap = QLinearGradient(0, 0, 0, 18)
    cap.setColorAt(0.0, QColor("#8ee08a"))
    cap.setColorAt(1.0, QColor("#4a9e58"))
    painter.setBrush(cap)
    painter.drawRect(QRectF(0, 0, 64, 16))
    painter.setBrush(QColor("#6cc36f"))
    painter.drawRect(QRectF(0, 0, 16, 8))
    painter.drawRect(QRectF(34, 0, 12, 6))
    # Dirt speckles
    painter.setBrush(QColor(255, 255, 255, 16))
    for x, y, w, h in ((8, 26, 6, 4), (28, 34, 8, 5), (46, 24, 5, 3), (18, 48, 10, 5)):
        painter.drawEllipse(QRectF(x, y, w, h))
    painter.end()
    return image


def _dirt() -> QImage:
    image = _image(64, 64)
    painter = _painter(image)
    painter.setPen(Qt.NoPen)
    base = QLinearGradient(0, 0, 0, 64)
    base.setColorAt(0.0, QColor("#5b3b26"))
    base.setColorAt(1.0, QColor("#3d2719"))
    painter.setBrush(base)
    painter.drawRect(QRectF(0, 0, 64, 64))
    painter.setBrush(QColor(255, 255, 255, 14))
    for x, y, w, h in ((6, 10, 6, 4), (28, 22, 9, 5), (48, 8, 5, 3),
                       (14, 40, 10, 5), (40, 52, 7, 4), (54, 34, 6, 4)):
        painter.drawEllipse(QRectF(x, y, w, h))
    painter.setBrush(QColor(0, 0, 0, 28))
    for x, y, w, h in ((20, 30, 5, 3), (36, 14, 4, 3), (4, 54, 7, 4)):
        painter.drawEllipse(QRectF(x, y, w, h))
    painter.end()
    return image


def _grass_strip() -> QImage:
    image = _image(64, 24)
    painter = _painter(image)
    painter.setPen(Qt.NoPen)
    gradient = QLinearGradient(0, 0, 0, 24)
    gradient.setColorAt(0.0, QColor("#9bea9a"))
    gradient.setColorAt(0.45, QColor("#63b96c"))
    gradient.setColorAt(1.0, QColor("#3d7a46"))
    painter.setBrush(gradient)
    painter.drawRect(QRectF(0, 0, 64, 24))
    painter.setBrush(QColor("#b7f5ad"))
    painter.drawRect(QRectF(0, 0, 64, 4))
    painter.setBrush(QColor("#4f9e5c"))
    for x in (4, 14, 26, 40, 52):
        painter.drawRect(QRectF(x, 8, 3, 7))
        painter.drawRect(QRectF(x + 2, 12, 2, 5))
    painter.end()
    return image


def _platform() -> QImage:
    image = _image(128, 32)
    painter = _painter(image)
    painter.setPen(Qt.NoPen)
    gradient = QLinearGradient(0, 0, 0, 32)
    gradient.setColorAt(0.0, QColor("#7fd98b"))
    gradient.setColorAt(0.35, QColor("#4f9e63"))
    gradient.setColorAt(1.0, QColor("#33221a"))
    painter.setBrush(gradient)
    painter.drawRoundedRect(QRectF(0, 0, 128, 32), 8, 8)
    painter.setBrush(QColor("#b7f5ad"))
    painter.drawRoundedRect(QRectF(4, 2, 120, 6), 3, 3)
    painter.setBrush(QColor(0, 0, 0, 35))
    painter.drawRect(QRectF(6, 22, 116, 4))
    painter.end()
    return image


def _spike() -> QImage:
    image = _image(32, 32)
    painter = _painter(image)
    painter.setPen(QPen(QColor("#59636f"), 1.5))
    gradient = QLinearGradient(0, 32, 0, 0)
    gradient.setColorAt(0.0, QColor("#7a8794"))
    gradient.setColorAt(1.0, QColor("#e3ebf3"))
    painter.setBrush(gradient)
    for index in range(3):
        path = QPainterPath(QPointF(index * 10 + 1, 31))
        path.lineTo(index * 10 + 6, 5)
        path.lineTo(index * 10 + 11, 31)
        path.closeSubpath()
        painter.drawPath(path)
    painter.end()
    return image


def _flag() -> QImage:
    image = _image(48, 72)
    painter = _painter(image)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#c9d6e4"))
    painter.drawRoundedRect(QRectF(8, 4, 5, 64), 2, 2)
    gradient = QLinearGradient(13, 4, 44, 32)
    gradient.setColorAt(0.0, QColor("#ffd166"))
    gradient.setColorAt(1.0, QColor("#ff7a59"))
    painter.setBrush(gradient)
    path = QPainterPath(QPointF(13, 6))
    path.lineTo(44, 15)
    path.lineTo(13, 30)
    path.closeSubpath()
    painter.drawPath(path)
    painter.setBrush(QColor("#8896a6"))
    painter.drawEllipse(QRectF(4, 64, 14, 6))
    painter.end()
    return image


def _particle() -> QImage:
    image = _image(32, 32)
    painter = _painter(image)
    gradient = QRadialGradient(16, 16, 16)
    gradient.setColorAt(0.0, QColor(255, 255, 255, 255))
    gradient.setColorAt(0.45, QColor(255, 220, 160, 190))
    gradient.setColorAt(1.0, QColor(255, 180, 90, 0))
    painter.setPen(Qt.NoPen)
    painter.setBrush(gradient)
    painter.drawEllipse(QRectF(0, 0, 32, 32))
    painter.end()
    return image


def _tileset() -> QImage:
    image = _image(128, 32)
    painter = _painter(image)
    painter.setPen(Qt.NoPen)
    # 0: grass block, 1: dirt, 2: stone, 3: brick
    tile = QRectF(0, 0, 32, 32)
    grass = QLinearGradient(0, 0, 0, 32)
    grass.setColorAt(0, QColor("#74c97c"))
    grass.setColorAt(0.4, QColor("#4c8a53"))
    grass.setColorAt(1, QColor("#4a3123"))
    painter.setBrush(grass)
    painter.drawRect(tile)
    painter.setBrush(QColor("#8de096"))
    painter.drawRect(QRectF(0, 0, 32, 7))
    painter.setBrush(QColor("#4a3123"))
    painter.drawRect(QRectF(0, 12, 32, 20))
    painter.setBrush(QColor(255, 255, 255, 20))
    painter.drawEllipse(QRectF(6, 20, 5, 4))
    painter.drawEllipse(QRectF(20, 26, 7, 4))
    painter.setBrush(QColor("#5b4130"))
    painter.drawRect(QRectF(32, 0, 32, 32))
    painter.setBrush(QColor(0, 0, 0, 30))
    painter.drawRect(QRectF(36, 8, 6, 5))
    painter.drawRect(QRectF(52, 22, 8, 5))
    painter.setBrush(QColor("#7d8794"))
    painter.drawRect(QRectF(64, 0, 32, 32))
    painter.setBrush(QColor("#95a1ae"))
    painter.drawRect(QRectF(68, 4, 12, 8))
    painter.drawRect(QRectF(84, 18, 8, 9))
    painter.setBrush(QColor("#8e5745"))
    painter.drawRect(QRectF(96, 0, 32, 32))
    painter.setBrush(QColor("#6f4033"))
    painter.drawRect(QRectF(96, 15, 32, 2))
    painter.drawRect(QRectF(111, 0, 2, 15))
    painter.drawRect(QRectF(103, 17, 2, 15))
    painter.end()
    return image


def _background() -> QImage:
    image = _image(960, 540)
    painter = _painter(image)
    sky = QLinearGradient(0, 0, 0, 540)
    sky.setColorAt(0.0, QColor("#1b2a44"))
    sky.setColorAt(0.45, QColor("#3c6b91"))
    sky.setColorAt(0.75, QColor("#78a7bb"))
    sky.setColorAt(1.0, QColor("#c9d6c8"))
    painter.setPen(Qt.NoPen)
    painter.setBrush(sky)
    painter.drawRect(QRectF(0, 0, 960, 540))
    # Moon
    painter.setBrush(QColor(255, 245, 210, 230))
    painter.drawEllipse(QRectF(730, 70, 92, 92))
    painter.setBrush(QColor(255, 245, 210, 30))
    painter.drawEllipse(QRectF(706, 46, 140, 140))
    # Clouds
    painter.setBrush(QColor(255, 255, 255, 40))
    for x, y, w in ((90, 120, 150), (300, 80, 110), (520, 150, 190), (760, 210, 120)):
        painter.drawRoundedRect(QRectF(x, y, w, 26), 13, 13)
        painter.drawEllipse(QRectF(x + w * 0.2, y - 12, w * 0.35, 40))
    # Hills
    painter.setBrush(QColor("#2c4a52"))
    hills = QPainterPath()
    hills.moveTo(0, 420)
    hills.cubicTo(180, 320, 330, 470, 520, 390)
    hills.cubicTo(680, 320, 820, 450, 960, 380)
    hills.lineTo(960, 540)
    hills.lineTo(0, 540)
    hills.closeSubpath()
    painter.drawPath(hills)
    painter.setBrush(QColor("#20363c"))
    near = QPainterPath()
    near.moveTo(0, 480)
    near.cubicTo(220, 420, 380, 520, 600, 460)
    near.cubicTo(780, 410, 880, 500, 960, 470)
    near.lineTo(960, 540)
    near.lineTo(0, 540)
    near.closeSubpath()
    painter.drawPath(near)
    painter.end()
    return image


def write_art_pack(assets) -> Dict[str, str]:
    """Write the built-in art pack into ``assets`` and return rel->rel paths."""
    pack = {
        "player.png": _player(),
        "coin.png": _coin(),
        "ground.png": _ground(),
        "platform.png": _platform(),
        "spike.png": _spike(),
        "flag.png": _flag(),
        "particle.png": _particle(),
        "tileset.png": _tileset(),
        "background.png": _background(),
        "dirt.png": _dirt(),
        "grass_strip.png": _grass_strip(),
    }
    result = {}
    for filename, image in pack.items():
        rel = f"assets/{filename}"
        _save(image, assets.absolute(rel))
        result[filename] = rel
    assets.invalidate()
    return result


# ---------------------------------------------------------------------------
# Audio
# ---------------------------------------------------------------------------

def _write_wav(path: str, samples, rate: int = 22050) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        frames = bytearray()
        for sample in samples:
            value = int(max(-1.0, min(1.0, sample)) * 32767)
            frames += struct.pack("<h", value)
        handle.writeframes(bytes(frames))


def _tone(freq_start: float, freq_end: float, duration: float, volume: float = 0.5,
          wave_shape: str = "sine") -> list:
    rate = 22050
    total = int(rate * duration)
    samples = []
    phase = 0.0
    for index in range(total):
        t = index / max(1, total - 1)
        freq = freq_start + (freq_end - freq_start) * t
        phase += 2 * math.pi * freq / rate
        if wave_shape == "square":
            value = 1.0 if math.sin(phase) >= 0 else -1.0
        else:
            value = math.sin(phase)
        envelope = min(1.0, index / max(1, rate * 0.005)) * (1.0 - t) ** 1.6
        samples.append(value * envelope * volume)
    return samples


def write_audio_pack(assets) -> Dict[str, str]:
    coin = _tone(880, 1320, 0.16, 0.35)
    jump = _tone(360, 720, 0.18, 0.3)
    hit = _tone(220, 70, 0.22, 0.4, "square")
    win = _tone(660, 990, 0.5, 0.35)
    files = {
        "coin.wav": coin,
        "jump.wav": jump,
        "hit.wav": hit,
        "win.wav": win,
    }
    result = {}
    for filename, samples in files.items():
        rel = f"assets/{filename}"
        _write_wav(assets.absolute(rel), samples)
        result[filename] = rel
    return result
