"""Pebble Engine launcher.

Run with:
    python main.py                open the project hub
    python main.py path/to/game   open a specific project
"""

from __future__ import annotations

import os
import sys
import traceback

# Point Qt at the Windows font directory before it initialises its font engine.
os.environ.setdefault(
    "QT_QPA_FONTDIR",
    os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts"),
)


def main(argv=None) -> int:
    argv = list(sys.argv if argv is None else argv)
    try:
        from PySide6.QtGui import QIcon
        from PySide6.QtWidgets import QApplication, QMessageBox
    except ImportError:
        print("Pebble needs PySide6. Install it with:  pip install PySide6")
        return 1

    from pebble.constants import ENGINE_VERSION
    from pebble.editor.dialogs import ProjectHubDialog, add_recent_project
    from pebble.editor.icons import editor_logo
    from pebble.editor.main_window import MainWindow
    from pebble.editor.theme import apply_theme
    from pebble.project import Project

    app = QApplication(argv)
    app.setApplicationName("Pebble Engine")
    app.setOrganizationName("Pebble")
    app.setApplicationDisplayName(f"Pebble Engine {ENGINE_VERSION}")
    apply_theme(app)
    app.setWindowIcon(QIcon(editor_logo(128)))

    project = None
    arguments = [arg for arg in argv[1:] if not arg.startswith("-")]
    if arguments:
        candidate = arguments[0]
        try:
            project = Project.open(candidate)
        except Exception as exc:
            QMessageBox.critical(None, "Could not open project", f"{candidate}\n\n{exc}")
            return 1
    if project is None:
        hub = ProjectHubDialog()
        if hub.exec() != ProjectHubDialog.Accepted or hub.project is None:
            return 0
        project = hub.project

    add_recent_project(project.root)
    window = MainWindow(project)
    window.show()
    return app.exec()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        details = traceback.format_exc()
        log_path = os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), "pebble_crash.log")
        try:
            with open(log_path, "w", encoding="utf-8") as handle:
                handle.write(details)
        except OSError:
            log_path = ""
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox

            app = QApplication.instance() or QApplication(sys.argv[:1])
            note = f"\n\nDetails were written to:\n{log_path}" if log_path else ""
            QMessageBox.critical(None, "Pebble Engine", details[-3000:] + note)
        except Exception:
            traceback.print_exc()
            if sys.stdin is not None and sys.stdin.isatty():
                input("Pebble hit an unexpected error. Press Enter to close.")
