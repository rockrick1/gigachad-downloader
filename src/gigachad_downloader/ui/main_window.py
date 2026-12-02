from __future__ import annotations

from collections.abc import Iterable

from PySide6.QtCore import Qt, Slot
from PySide6.QtWidgets import (
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..core.models import DownloadStatus, PlaylistItem
from ..services.directory_picker import choose_directory
from ..services.download_manager import DownloadManager


class MainWindow(QMainWindow):
    def __init__(self, manager: DownloadManager):
        super().__init__()
        self.manager = manager
        self.items_by_id: dict[str, QListWidgetItem] = {}
        self.log_lines: list[str] = []
        self.setWindowTitle("Gigachad Downloader")
        self.resize(900, 620)
        self._build_ui()
        self._connect_signals()

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)

        settings = QGroupBox("Playlist")
        form = QFormLayout(settings)
        self.name_edit = QLineEdit("New playlist")
        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("https://www.youtube.com/playlist?list=...")
        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText("Folder for downloaded MP3 files")
        browse_button = QPushButton("Browse…")
        browse_button.clicked.connect(self._browse_output)
        output_row = QHBoxLayout()
        output_row.addWidget(self.output_edit)
        output_row.addWidget(browse_button)
        form.addRow("Name", self.name_edit)
        form.addRow("Playlist URL", self.url_edit)
        form.addRow("Download folder", output_row)
        layout.addWidget(settings)

        actions = QHBoxLayout()
        self.fetch_button = QPushButton("Fetch playlist")
        self.download_button = QPushButton("Download pending")
        self.cancel_button = QPushButton("Cancel")
        self.clear_history_button = QPushButton("Clear history")
        self.cancel_button.setEnabled(False)
        actions.addWidget(self.fetch_button)
        actions.addWidget(self.download_button)
        actions.addWidget(self.cancel_button)
        actions.addWidget(self.clear_history_button)
        actions.addStretch()
        layout.addLayout(actions)

        self.entries = QListWidget()
        layout.addWidget(QLabel("Playlist entries"))
        layout.addWidget(self.entries, stretch=3)

        layout.addWidget(QLabel("Logs"))
        log_search_row = QHBoxLayout()
        log_search_row.addWidget(QLabel("Search"))
        self.log_search = QLineEdit()
        self.log_search.setPlaceholderText("Filter logs by title, video ID, or error text")
        log_search_row.addWidget(self.log_search)
        layout.addLayout(log_search_row)
        self.logs = QPlainTextEdit()
        self.logs.setReadOnly(True)
        self.logs.setMaximumBlockCount(2000)
        layout.addWidget(self.logs, stretch=2)

        self.statusBar().showMessage("Ready")

    def _connect_signals(self) -> None:
        self.fetch_button.clicked.connect(self._fetch)
        self.download_button.clicked.connect(self._download)
        self.cancel_button.clicked.connect(self.manager.cancel)
        self.clear_history_button.clicked.connect(self._clear_history)
        self.log_search.textChanged.connect(self._refresh_logs)
        self.manager.entries_ready.connect(self._show_entries)
        self.manager.status_changed.connect(self._update_status)
        self.manager.progress_changed.connect(self._update_progress)
        self.manager.log_message.connect(self._log)
        self.manager.error.connect(self._show_error)
        self.manager.busy_changed.connect(self._set_busy)
        self.manager.cache_cleared.connect(self._clear_entries)

    def _browse_output(self) -> None:
        directory = choose_directory(self, "Choose download folder", self.output_edit.text().strip())
        if directory:
            self.output_edit.setText(directory)

    def _valid_inputs(self) -> tuple[str, str, str] | None:
        name = self.name_edit.text().strip() or "New playlist"
        url = self.url_edit.text().strip()
        output_dir = self.output_edit.text().strip()
        if not url:
            self._show_error("Enter a playlist URL first.")
            return None
        if not output_dir:
            self._show_error("Choose a download folder first.")
            return None
        return name, url, output_dir

    def _fetch(self) -> None:
        inputs = self._valid_inputs()
        if inputs:
            self.manager.start_fetch(*inputs)

    def _download(self) -> None:
        inputs = self._valid_inputs()
        if inputs:
            self.manager.start_download(*inputs)

    def _clear_history(self) -> None:
        url = self.url_edit.text().strip()
        if not url:
            self._show_error("Enter a playlist URL first.")
            return

        answer = QMessageBox.question(
            self,
            "Clear playlist history",
            "Clear the cached download history for this playlist?\n\n"
            "Downloaded files will not be deleted.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.manager.clear_playlist_cache(url)

    @Slot(object)
    def _show_entries(self, entries: Iterable[PlaylistItem]) -> None:
        self.entries.clear()
        self.items_by_id.clear()
        for entry in entries:
            item = QListWidgetItem(f"{entry.title}  [{DownloadStatus.PENDING}]")
            item.setData(Qt.ItemDataRole.UserRole, entry.video_id)
            self.entries.addItem(item)
            self.items_by_id[entry.video_id] = item
        self.statusBar().showMessage(f"Fetched {len(self.items_by_id)} entries")

    @Slot(str, str)
    def _update_status(self, video_id: str, status: str) -> None:
        item = self.items_by_id.get(video_id)
        if item:
            title = item.text().split("  [", 1)[0]
            item.setText(f"{title}  [{status}]")

    @Slot(str, float)
    def _update_progress(self, video_id: str, percent: float) -> None:
        item = self.items_by_id.get(video_id)
        if item:
            title = item.text().split("  [", 1)[0]
            item.setText(f"{title}  [downloading {percent:.1f}%]")

    @Slot(str)
    def _log(self, message: str) -> None:
        self.log_lines.append(message)
        if len(self.log_lines) > 2000:
            del self.log_lines[:-2000]
        self._refresh_logs()

    @Slot()
    def _refresh_logs(self) -> None:
        search = self.log_search.text().strip().casefold()
        visible_lines = [line for line in self.log_lines if not search or search in line.casefold()]
        self.logs.setPlainText("\n".join(visible_lines))
        scrollbar = self.logs.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    @Slot()
    def _clear_entries(self) -> None:
        self.entries.clear()
        self.items_by_id.clear()
        self.statusBar().showMessage("Cache cleared; fetch the playlist to reload entries")

    @Slot(str)
    def _show_error(self, message: str) -> None:
        self._log(f"ERROR: {message}")
        QMessageBox.critical(self, "Gigachad Downloader", message)

    @Slot(bool)
    def _set_busy(self, busy: bool) -> None:
        self.fetch_button.setEnabled(not busy)
        self.download_button.setEnabled(not busy)
        self.cancel_button.setEnabled(busy)
        self.clear_history_button.setEnabled(not busy)
        self.statusBar().showMessage("Working…" if busy else "Ready")
