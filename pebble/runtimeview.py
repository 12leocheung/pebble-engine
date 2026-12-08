"""A reusable widget that displays a running game.

Used by the editor's Game tab and by exported player builds, so both show the
exact same pixels.  The game renders at its design resolution and is
letterboxed into the widget, which keeps gameplay identical at any window
size.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QPainter
from PySide6.QtWidgets import QWidget

from .input import key_name_from_qt
from .math2d import Vec2

__all__ = ["GameSurface"]


class GameSurface(QWidget):
    focus_lost = Signal()

    def __init__(self, runtime=None, parent=None, fill_color: str = "#0b0e14"):
        super().__init__(parent)
        self.runtime = None
        self.fill_color = QColor(fill_color)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)
        self._letterbox = QRectF()
        self._scale = 1.0
        self._offset = QPointF(0, 0)
        self.show_letterbox_frame = True
        self._locked = False
        self._lock_center = None
        self._user_released = False
        if runtime is not None:
            self.set_runtime(runtime)

    # -- geometry -------------------------------------------------------------
    def set_runtime(self, runtime) -> None:
        previous = self.runtime
        if previous is not None and previous is not runtime:
            previous.input.remove_mouse_lock_listener(self._sync_mouse_lock)
            self._apply_mouse_lock(False)
            self._user_released = False
        self.runtime = runtime
        if runtime is not None:
            runtime.input.add_mouse_lock_listener(self._sync_mouse_lock)
        self._sync_mouse_lock()
        self.update()

    # -- pointer capture ------------------------------------------------------
    def _can_capture(self) -> bool:
        """Only the focused, visible view on the active window holds the cursor."""
        if self.runtime is None or not self.isVisible() or not self.hasFocus():
            return False
        window = self.window()
        return window is None or window.isActiveWindow()

    def _sync_mouse_lock(self, _locked=None) -> None:
        wanted = bool(self.runtime is not None
                      and self.runtime.input.mouse_lock_wanted
                      and not self._user_released
                      and self._can_capture())
        self._apply_mouse_lock(wanted)

    def _apply_mouse_lock(self, locked: bool) -> None:
        if locked == self._locked:
            return
        self._locked = locked
        if self.runtime is None:
            return
        input_state = self.runtime.input
        if locked:
            self.setCursor(Qt.BlankCursor)
            self._lock_center = self.rect().center()
            input_state.mouse_position = Vec2(input_state.viewport_size.x * 0.5,
                                              input_state.viewport_size.y * 0.5)
            self._warp_to_center()
            try:
                self.grabMouse()
            except Exception:
                pass
        else:
            self.unsetCursor()
            self._lock_center = None
            try:
                self.releaseMouse()
            except Exception:
                pass
        input_state.set_mouse_locked(locked)

    def _warp_to_center(self) -> None:
        if self._lock_center is None:
            return
        self._lock_center = self.rect().center()
        try:
            QCursor.setPos(self.mapToGlobal(self._lock_center))
        except Exception:
            pass

    def _compute_fit(self) -> None:
        if self.runtime is None:
            self._letterbox = QRectF()
            self._scale = 1.0
            self._offset = QPointF(0, 0)
            return
        view_w, view_h = self.runtime.viewport
        if view_w <= 0 or view_h <= 0:
            return
        scale = min(self.width() / view_w, self.height() / view_h)
        target_w = view_w * scale
        target_h = view_h * scale
        offset_x = (self.width() - target_w) / 2.0
        offset_y = (self.height() - target_h) / 2.0
        self._scale = max(0.0001, scale)
        self._offset = QPointF(offset_x, offset_y)
        self._letterbox = QRectF(offset_x, offset_y, target_w, target_h)

    def widget_to_game(self, point: QPointF):
        self._compute_fit()
        if self._scale <= 0:
            return Vec2()
        return Vec2(
            (point.x() - self._offset.x()) / self._scale,
            (point.y() - self._offset.y()) / self._scale,
        )

    # -- events ---------------------------------------------------------------
    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._compute_fit()
        if self._locked:
            self._warp_to_center()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.fill_color)
        if self.runtime is None:
            painter.setPen(QColor("#4d5a6b"))
            painter.setFont(QFont("Segoe UI", 12))
            painter.drawText(self.rect(), Qt.AlignCenter, "No game is running")
            painter.end()
            return
        self._compute_fit()
        painter.save()
        painter.setClipRect(self._letterbox)
        painter.translate(self._offset)
        painter.scale(self._scale, self._scale)
        try:
            self.runtime.render(painter, self.runtime.viewport)
        except Exception as exc:  # keep the editor alive if a draw fails
            self.runtime.report_error(f"Render error: {exc}")
        painter.restore()
        if self.show_letterbox_frame:
            painter.setPen(QColor(255, 255, 255, 22))
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(self._letterbox.adjusted(-1, -1, 1, 1))
        painter.end()

    def mouseMoveEvent(self, event) -> None:
        if self.runtime is not None:
            if self._locked and self._lock_center is not None:
                # While captured the cursor is pinned to the middle of the view;
                # its offset from there is this frame's look delta.
                self._compute_fit()
                center = self._lock_center
                dx = (event.position().x() - center.x()) / self._scale
                dy = (event.position().y() - center.y()) / self._scale
                if dx or dy:
                    self.runtime.input.feed_mouse_delta(dx, dy)
                    self._warp_to_center()
                return
            point = self.widget_to_game(event.position())
            self.runtime.input.feed_mouse_move(point.x, point.y)
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event) -> None:
        if self.runtime is not None:
            self.setFocus(Qt.MouseFocusReason)
            point = self.widget_to_game(event.position())
            self.runtime.input.feed_mouse_move(point.x, point.y)
            self.runtime.input.feed_mouse_down(self._qt_button(event.button()))
            # Clicking a game that wants the pointer captures it again after Esc.
            if self._user_released:
                self._user_released = False
                self._sync_mouse_lock()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self.runtime is not None:
            self.runtime.input.feed_mouse_up(self._qt_button(event.button()))
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event) -> None:
        if self.runtime is not None:
            self.runtime.input.feed_wheel(event.angleDelta().y() / 120.0)
        super().wheelEvent(event)

    def keyPressEvent(self, event) -> None:
        if self.runtime is not None:
            if event.key() == Qt.Key_Escape and self._locked:
                # Esc hands the cursor back and it stays back until a click, so
                # the game's standing request cannot snatch it again straight
                # away.
                self._user_released = True
                self.runtime.input.unlock_mouse()
            key = key_name_from_qt(event)
            if key:
                self.runtime.input.feed_key_down(key, event.isAutoRepeat())
                return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:
        if self.runtime is not None:
            key = key_name_from_qt(event)
            if key:
                self.runtime.input.feed_key_up(key)
                return
        super().keyReleaseEvent(event)

    @staticmethod
    def _qt_button(button) -> int:
        if button == Qt.LeftButton:
            return 0
        if button == Qt.RightButton:
            return 1
        if button == Qt.MiddleButton:
            return 2
        return 0

    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        self._sync_mouse_lock()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._sync_mouse_lock()

    def focusOutEvent(self, event) -> None:
        if self.runtime is not None:
            self.runtime.input.keys_down.clear()
            self.runtime.input.mouse_buttons.clear()
        self._apply_mouse_lock(False)
        self.focus_lost.emit()
        super().focusOutEvent(event)

    def hideEvent(self, event) -> None:
        self._apply_mouse_lock(False)
        super().hideEvent(event)
