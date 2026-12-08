"""Asset database for a Pebble project.

Assets are referenced by project-relative paths (e.g. ``assets/player.png``)
which keeps project files readable and Git-friendly.  Textures are cached as
QPixmaps; audio is delegated to :mod:`pebble.audio`.
"""

from __future__ import annotations

import os
import shutil
import time
from typing import Dict, Iterable, List, Optional, Tuple

from PySide6.QtGui import QPixmap, QImage, QColor, QPainter

__all__ = ["AssetDatabase", "Asset", "TEXTURE_EXT", "AUDIO_EXT", "KIND_COLORS"]

TEXTURE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
AUDIO_EXT = {".wav", ".ogg", ".mp3", ".flac"}
SCENE_EXT = {".pebblescene"}
PREFAB_EXT = {".pebbleprefab"}
SCRIPT_EXT = {".py"}

KIND_COLORS = {
    "texture": "#63b3ed",
    "audio": "#f6ad55",
    "scene": "#68d391",
    "prefab": "#b794f4",
    "script": "#f6e05e",
    "other": "#a0aec0",
}


class Asset:
    __slots__ = ("rel", "kind", "abspath", "mtime", "size")

    def __init__(self, rel: str, kind: str, abspath: str):
        self.rel = rel
        self.kind = kind
        self.abspath = abspath
        try:
            stat = os.stat(abspath)
            self.mtime = stat.st_mtime
            self.size = stat.st_size
        except OSError:
            self.mtime = 0.0
            self.size = 0

    @property
    def name(self) -> str:
        return os.path.basename(self.rel)

    @property
    def stem(self) -> str:
        return os.path.splitext(self.name)[0]

    @property
    def ext(self) -> str:
        return os.path.splitext(self.rel)[1].lower()

    def __repr__(self) -> str:
        return f"<Asset {self.rel} {self.kind}>"


def asset_kind(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    if ext in TEXTURE_EXT:
        return "texture"
    if ext in AUDIO_EXT:
        return "audio"
    if ext in SCENE_EXT:
        return "scene"
    if ext in PREFAB_EXT:
        return "prefab"
    if ext in SCRIPT_EXT:
        return "script"
    return "other"


class AssetDatabase:
    SKIP_DIRS = {".git", "__pycache__", ".pebble", "build", "export", ".venv", "venv"}

    def __init__(self, project_dir: str):
        self.root = os.path.abspath(project_dir)
        self._pixmaps: Dict[str, QPixmap] = {}
        self._scaled: Dict[Tuple[str, int, int], QPixmap] = {}
        self._imported_at: Dict[str, float] = {}
        self.missing_texture = self._make_missing_texture()

    # -- paths ----------------------------------------------------------------
    def relative(self, abspath: str) -> str:
        try:
            rel = os.path.relpath(abspath, self.root)
        except ValueError:
            return abspath
        return rel.replace("\\", "/")

    def absolute(self, rel: str) -> str:
        if not rel:
            return ""
        if os.path.isabs(rel):
            return rel
        return os.path.join(self.root, rel.replace("/", os.sep))

    def exists(self, rel: str) -> bool:
        return bool(rel) and os.path.exists(self.absolute(rel))

    def ensure_dirs(self) -> None:
        for folder in ("assets", "scenes", "scripts"):
            os.makedirs(os.path.join(self.root, folder), exist_ok=True)

    # -- scanning -------------------------------------------------------------
    def scan(self) -> List[Asset]:
        results: List[Asset] = []
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = sorted(d for d in dirnames if d not in self.SKIP_DIRS and not d.startswith("."))
            for filename in sorted(filenames):
                if filename.startswith("."):
                    continue
                abspath = os.path.join(dirpath, filename)
                rel = self.relative(abspath)
                kind = asset_kind(rel)
                if kind == "other" and not rel.lower().endswith((".json", ".txt", ".md", ".csv")):
                    continue
                results.append(Asset(rel, kind, abspath))
        return results

    def list_of_kind(self, kind: str) -> List[Asset]:
        return [a for a in self.scan() if a.kind == kind]

    def find_by_stem(self, stem: str) -> Optional[Asset]:
        for asset in self.scan():
            if asset.stem == stem:
                return asset
        return None

    # -- textures -------------------------------------------------------------
    @staticmethod
    def _make_missing_texture() -> QPixmap:
        pix = QPixmap(64, 64)
        pix.fill(QColor("#d9467a"))
        painter = QPainter(pix)
        painter.fillRect(0, 0, 32, 32, QColor("#8f2b52"))
        painter.fillRect(32, 32, 32, 32, QColor("#8f2b52"))
        painter.setPen(QColor(255, 255, 255, 120))
        painter.drawRect(0, 0, 63, 63)
        painter.end()
        return pix

    def texture(self, rel: str) -> QPixmap:
        if not rel:
            return self.missing_texture
        cached = self._pixmaps.get(rel)
        modified = self._file_mtime(rel)
        if cached is not None and self._imported_at.get(rel) == modified:
            return cached
        path = self.absolute(rel)
        pixmap = QPixmap(path) if os.path.exists(path) else QPixmap()
        if pixmap.isNull():
            pixmap = self.missing_texture
        self._pixmaps[rel] = pixmap
        self._imported_at[rel] = modified
        return pixmap

    def image(self, rel: str) -> QImage:
        return self.texture(rel).toImage()

    def _file_mtime(self, rel: str) -> float:
        try:
            return os.path.getmtime(self.absolute(rel))
        except OSError:
            return 0.0

    def texture_size(self, rel: str) -> Tuple[int, int]:
        pix = self.texture(rel)
        return pix.width(), pix.height()

    def invalidate(self, rel: Optional[str] = None) -> None:
        if rel is None:
            self._pixmaps.clear()
            self._scaled.clear()
            self._imported_at.clear()
        else:
            self._pixmaps.pop(rel, None)
            self._imported_at.pop(rel, None)

    # -- import ---------------------------------------------------------------
    def import_file(self, source: str, subfolder: str = "assets") -> str:
        source = os.path.abspath(source)
        if not os.path.exists(source):
            raise FileNotFoundError(source)
        target_dir = os.path.join(self.root, subfolder)
        os.makedirs(target_dir, exist_ok=True)
        base = os.path.basename(source)
        name, ext = os.path.splitext(base)
        target = os.path.join(target_dir, base)
        counter = 1
        while os.path.exists(target):
            target = os.path.join(target_dir, f"{name}_{counter}{ext}")
            counter += 1
        shutil.copy2(source, target)
        rel = self.relative(target)
        self.invalidate(rel)
        return rel

    def create_texture(self, rel: str, width: int, height: int, fill: QColor) -> str:
        path = self.absolute(rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        image = QImage(width, height, QImage.Format_ARGB32)
        image.fill(fill)
        image.save(path)
        self.invalidate(rel)
        return rel

    def unique_path(self, folder: str, stem: str, ext: str) -> str:
        candidate = f"{folder}/{stem}{ext}"
        counter = 1
        while self.exists(candidate):
            candidate = f"{folder}/{stem}_{counter}{ext}"
            counter += 1
        return candidate

    def __repr__(self) -> str:
        return f"<AssetDatabase {self.root}>"
