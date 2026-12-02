from __future__ import annotations

from collections.abc import Iterable

from PySide6.QtCore import Qt, Slot
from PySide6.QtWidgets import (
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QComboBox,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..core.models import PlaylistItem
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
        self._reload_saved_playlists()

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)

        settings = QGroupBox("Playlist")
        form = QFormLayout(settings)
        self.playlist_combo = QComboBox()
        self.playlist_combo.setMinimumWidth(320)
        self.save_button = QPushButton("Save")
        self.delete_button = QPushButton("Delete")
        saved_playlist_row = QHBoxLayout()
        saved_playlist_row.addWidget(self.playlist_combo, stretch=1)
        saved_playlist_row.addWidget(self.save_button)
        saved_playlist_row.addWidget(self.delete_button)
        self.playlist_summary = QLabel()
        self.playlist_summary.setWordWrap(True)
        form.addRow("Saved playlist", saved_playlist_row)
        form.addRow("Summary", self.playlist_summary)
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
        self.fetch_button = QPushButton("Refresh playlist")
        self.download_button = QPushButton("Download new")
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
        self.playlist_combo.currentIndexChanged.connect(self._load_selected_playlist)
        self.save_button.clicked.connect(self._save_playlist)
        self.delete_button.clicked.connect(self._delete_selected_playlist)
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

    def _save_playlist(self) -> None:
        inputs = self._valid_inputs()
        if not inputs:
            return
        playlist = self.manager.save_playlist(*inputs)
        if playlist is not None:
            self._reload_saved_playlists(preferred_id=playlist.playlist_id)
            self.statusBar().showMessage(f"Saved playlist: {playlist.name}")

    def _delete_selected_playlist(self) -> None:
        playlist_id = self.playlist_combo.currentData()
        if not playlist_id:
            self._show_error("Select a saved playlist first.")
            return
        playlist = self.manager.database.get_playlist(playlist_id)
        if playlist is None:
            self._reload_saved_playlists(select_first=False)
            return

        answer = QMessageBox.question(
            self,
            "Delete saved playlist",
            f"Delete the saved playlist '{playlist.name}' and its cached history?\n\n"
            "Downloaded files will not be deleted.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes and self.manager.delete_playlist(playlist_id):
            self._reload_saved_playlists(select_first=False)

    def _reload_saved_playlists(self, preferred_id: str | None = None, *, select_first: bool = True) -> None:
        current_id = preferred_id
        if current_id is None:
            current_url = self.url_edit.text().strip()
            if current_url:
                current_playlist = self.manager.database.find_playlist(current_url)
                current_id = current_playlist.playlist_id if current_playlist else None
            if current_id is None:
                current_id = self.playlist_combo.currentData()

        playlists = self.manager.database.list_playlists()
        self.playlist_combo.blockSignals(True)
        self.playlist_combo.clear()
        self.playlist_combo.addItem("New playlist", None)
        selected_index = 0
        for index, playlist in enumerate(playlists, start=1):
            counts = self.manager.database.playlist_counts(playlist.playlist_id)
            label = f"{playlist.name} ({counts['downloaded']}/{counts['total']} downloaded)"
            if counts["failed"]:
                label += f" — {counts['failed']} failed"
            self.playlist_combo.addItem(label, playlist.playlist_id)
            self.playlist_combo.setItemData(index, playlist.url, Qt.ItemDataRole.ToolTipRole)
            if playlist.playlist_id == current_id:
                selected_index = index
        if current_id is None and select_first and playlists:
            selected_index = 1
        self.playlist_combo.setCurrentIndex(selected_index)
        self.playlist_combo.blockSignals(False)
        self._load_selected_playlist(selected_index)

    @Slot(int)
    def _load_selected_playlist(self, _index: int) -> None:
        playlist_id = self.playlist_combo.currentData()
        if not playlist_id:
            self.name_edit.setText("New playlist")
            self.url_edit.clear()
            self.output_edit.clear()
            self.playlist_summary.setText("No saved playlist selected")
            self.playlist_summary.setToolTip("")
            self.entries.clear()
            self.items_by_id.clear()
            self.statusBar().showMessage("No saved playlist selected")
            return

        playlist = self.manager.database.get_playlist(playlist_id)
        if playlist is None:
            return
        self.name_edit.setText(playlist.name)
        self.url_edit.setText(playlist.url)
        self.output_edit.setText(playlist.download_dir)
        counts = self.manager.database.playlist_counts(playlist.playlist_id)
        summary = (
            f"{counts['total']} entries · {counts['downloaded']} downloaded · "
            f"{counts['pending']} pending · {counts['failed']} failed"
        )
        if playlist.last_sync_error:
            summary += f" · Last sync failed at {playlist.last_sync_at}"
        elif playlist.last_success_at:
            summary += f" · Last sync: {playlist.last_success_at}"
        elif playlist.last_sync_at:
            summary += f" · Last attempt: {playlist.last_sync_at}"
        self.playlist_summary.setText(summary)
        self.playlist_summary.setToolTip(playlist.last_sync_error or "")
        self._show_entries(self.manager.database.cached_items(playlist.playlist_id))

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
            item = QListWidgetItem(f"{entry.title}  [{entry.status.value}]")
            item.setData(Qt.ItemDataRole.UserRole, entry.video_id)
            if entry.error:
                item.setToolTip(entry.error)
            self.entries.addItem(item)
            self.items_by_id[entry.video_id] = item
        self.statusBar().showMessage(f"Showing {len(self.items_by_id)} cached entries")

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
        self._reload_saved_playlists()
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
        self.playlist_combo.setEnabled(not busy)
        self.save_button.setEnabled(not busy)
        self.delete_button.setEnabled(not busy)
        if not busy:
            self._reload_saved_playlists()
        self.statusBar().showMessage("Working…" if busy else "Ready")
