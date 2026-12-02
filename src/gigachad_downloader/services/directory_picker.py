from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QWidget


def choose_directory(parent: QWidget, caption: str, initial: str = "") -> str:
    """Use the desktop's native directory picker when Linux provides one."""
    if sys.platform == "linux":
        result = _choose_linux_directory(caption, initial)
        if result is not None:
            return result

    # On Windows/macOS this static Qt call uses the platform-native picker.
    return QFileDialog.getExistingDirectory(
        parent,
        caption,
        initial,
        QFileDialog.Option.ShowDirsOnly,
    )


def choose_file(
    parent: QWidget,
    caption: str,
    initial: str = "",
    file_filter: str = "All files (*)",
) -> str:
    """Open the platform-native file picker and return the selected path."""
    filename, _selected_filter = QFileDialog.getOpenFileName(
        parent,
        caption,
        initial,
        file_filter,
    )
    return filename


def _choose_linux_directory(caption: str, initial: str) -> str | None:
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
    home = initial or str(Path.home())

    if "kde" in desktop or "plasma" in desktop:
        candidates = [
            ("kdialog", ["--getexistingdirectory", home, caption]),
            ("zenity", ["--file-selection", "--directory", f"--title={caption}"]),
        ]
    else:
        candidates = [
            ("zenity", ["--file-selection", "--directory", f"--title={caption}"]),
            ("kdialog", ["--getexistingdirectory", home, caption]),
        ]

    for executable, arguments in candidates:
        if not shutil.which(executable):
            continue
        try:
            completed = subprocess.run(
                [executable, *arguments],
                capture_output=True,
                text=True,
                check=False,
            )
        except OSError:
            continue

        if completed.returncode == 0:
            return completed.stdout.strip()
        # A launched picker returning non-zero normally means Cancel.
        return ""

    return None
