"""Audio playback built on QtMultimedia.

Sound effects use ``QSoundEffect`` (low latency, WAV), music uses
``QMediaPlayer`` (streaming, OGG/MP3).  If the platform has no audio backend
the whole module degrades to silent no-ops instead of raising, so games still
run in CI or on machines without sound hardware.
"""

from __future__ import annotations

import os
from typing import Dict, List, Optional

__all__ = ["AudioSystem", "audio_available"]

try:
    from PySide6.QtCore import QUrl
    from PySide6.QtMultimedia import QSoundEffect, QMediaPlayer, QAudioOutput

    audio_available = True
except Exception:  # pragma: no cover - depends on host multimedia libs
    QUrl = None  # type: ignore
    QSoundEffect = None  # type: ignore
    QMediaPlayer = None  # type: ignore
    QAudioOutput = None  # type: ignore
    audio_available = False


class AudioSystem:
    MAX_SFX = 24

    def __init__(self, assets=None):
        self.assets = assets
        self.enabled = audio_available
        self.master_volume = 0.8
        self.music_volume = 0.5
        self._effects: List = []
        self._effect_urls: Dict[str, object] = {}
        self._player = None
        self._output = None
        self._current_music: Optional[str] = None
        self._failed: set = set()

    # -- helpers --------------------------------------------------------------
    def _resolve(self, path: str) -> str:
        if not path:
            return ""
        if self.assets is not None:
            return self.assets.absolute(path)
        return path

    def _qurl(self, path: str):
        abs_path = self._resolve(path)
        if not abs_path or not os.path.exists(abs_path):
            return None
        return QUrl.fromLocalFile(abs_path)

    def _ensure_player(self):
        if not self.enabled:
            return None
        if self._player is None:
            try:
                self._player = QMediaPlayer()
                self._output = QAudioOutput()
                self._output.setVolume(self.music_volume * self.master_volume)
                self._player.setAudioOutput(self._output)
            except Exception:
                self.enabled = False
                return None
        return self._player

    # -- sfx ------------------------------------------------------------------
    def play(self, path: str, volume: float = 1.0, loop: bool = False):
        if not self.enabled or not QSoundEffect or not path:
            return None
        url = self._qurl(path)
        if url is None or path in self._failed:
            return None
        try:
            self._effects = [e for e in self._effects if e.status() != QSoundEffect.Status.Error]
            if len(self._effects) >= self.MAX_SFX:
                oldest = self._effects.pop(0)
                oldest.stop()
            effect = QSoundEffect()
            effect.setSource(url)
            effect.setVolume(max(0.0, min(1.0, volume * self.master_volume)))
            effect.setLoopCount(QSoundEffect.Loop.Infinite if loop else 1)
            effect.play()
            self._effects.append(effect)
            return effect
        except Exception:
            self._failed.add(path)
            return None

    # -- music ----------------------------------------------------------------
    def play_music(self, path: str, volume: Optional[float] = None, loop: bool = True):
        if not self.enabled:
            return
        player = self._ensure_player()
        if player is None:
            return
        url = self._qurl(path)
        if url is None:
            return
        if volume is not None:
            self.music_volume = max(0.0, min(1.0, volume))
        try:
            if self._current_music != path:
                player.setSource(url)
                self._current_music = path
            player.setLoops(QMediaPlayer.Loops.Infinite if loop else 1)
            self._apply_music_volume()
            player.play()
        except Exception:
            self._failed.add(path)

    def stop_music(self) -> None:
        if self._player is not None:
            try:
                self._player.stop()
            except Exception:
                pass
        self._current_music = None

    def _apply_music_volume(self) -> None:
        if self._output is not None:
            try:
                self._output.setVolume(self.music_volume * self.master_volume)
            except Exception:
                pass

    def set_master_volume(self, volume: float) -> None:
        self.master_volume = max(0.0, min(1.0, float(volume)))
        self._apply_music_volume()
        for effect in self._effects:
            try:
                effect.setVolume(self.master_volume)
            except Exception:
                pass

    def stop_all(self) -> None:
        for effect in self._effects:
            try:
                effect.stop()
            except Exception:
                pass
        self._effects.clear()
        self.stop_music()

    def __repr__(self) -> str:
        return f"<AudioSystem enabled={self.enabled}>"
