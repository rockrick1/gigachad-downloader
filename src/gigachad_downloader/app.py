from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from .core.database import CacheDatabase
from .core.paths import database_path
from .services.download_manager import DownloadManager
from .services.toolchain import ToolchainError, resolve_toolchain
from .services.yt_dlp_runner import YtDlpRunner
from .ui.main_window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    try:
        tools = resolve_toolchain()
    except ToolchainError as exc:
        QMessageBox.critical(None, "Gigachad Downloader", str(exc))
        return 1

    database = CacheDatabase(database_path())
    database.initialize()
    manager = DownloadManager(database, YtDlpRunner(tools))
    window = MainWindow(manager)
    window.show()
    return app.exec()
