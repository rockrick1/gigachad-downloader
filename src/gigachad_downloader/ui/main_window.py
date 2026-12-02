from __future__ import annotations

from collections.abc import Iterable

from PySide6.QtCore import QSettings, QPoint, Qt, Slot
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QComboBox,
    QCheckBox,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..core.models import DownloadStatus, PlaylistItem
from ..services.auth import CookieMode, CookieSettings, SUPPORTED_BROWSERS
from ..services.directory_picker import choose_directory, choose_file
from ..services.download_manager import DownloadManager


class _EntryRowWidget(QWidget):
    def __init__(self, entry: PlaylistItem):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 2, 8, 2)
        layout.setSpacing(12)

        self.title_label = QLabel(entry.title)
        self.title_label.setStyleSheet("font-weight: 600;")
        self.status_label = QLabel()
        self.status_label.setMinimumWidth(150)
        self.status_label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        self.status_label.setStyleSheet("color: #6b7280;")
        layout.addWidget(self.status_label)
        layout.addWidget(self.title_label, stretch=1)
        self.set_status(entry.status.value)
        if entry.error:
            self.setToolTip(entry.error)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def set_status(self, status: str) -> None:
        self.status_label.setText(f"{status}")

    def set_progress(self, percent: float) -> None:
        self.status_label.setText(f"downloading {percent:.1f}%")


class MainWindow(QMainWindow):
    def __init__(self, manager: DownloadManager):
        super().__init__()
        self.manager = manager
        self.preferences = QSettings("Gigachad Downloader", "Gigachad Downloader")
        self.entry_rows: dict[str, _EntryRowWidget] = {}
        self.log_lines: list[str] = []
        self.setWindowTitle("Gigachad Downloader")
        self.resize(900, 740)
        self._build_ui()
        self._connect_signals()
        self._load_auth_preferences()
        self._load_download_preferences()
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

        self.auth_group = QGroupBox("Authentication")
        auth_form = QFormLayout(self.auth_group)
        self.auth_mode_combo = QComboBox()
        self.auth_mode_combo.addItem("No cookies", CookieMode.NONE.value)
        self.auth_mode_combo.addItem("Browser cookies", CookieMode.BROWSER.value)
        self.auth_mode_combo.addItem("Cookie file", CookieMode.FILE.value)
        auth_form.addRow("Cookie mode", self.auth_mode_combo)

        self.auth_browser_combo = QComboBox()
        for browser in SUPPORTED_BROWSERS:
            self.auth_browser_combo.addItem(browser.title(), browser)
        chrome_index = self.auth_browser_combo.findData("chrome")
        if chrome_index >= 0:
            self.auth_browser_combo.setCurrentIndex(chrome_index)
        self.auth_spec_edit = QLineEdit()
        self.auth_spec_edit.setPlaceholderText("Optional profile/keyring, e.g. chrome:Default")
        self.auth_spec_edit.setToolTip(
            "Optional yt-dlp browser spec. Leave empty to use the selected browser. "
            "Examples: chrome:Default or chrome+gnomekeyring:Default"
        )
        browser_row = QHBoxLayout()
        browser_row.addWidget(self.auth_browser_combo)
        browser_row.addWidget(self.auth_spec_edit, stretch=1)
        self.auth_browser_widget = QWidget()
        self.auth_browser_widget.setLayout(browser_row)
        self.auth_browser_row = auth_form.rowCount()
        auth_form.addRow("Browser", self.auth_browser_widget)

        self.cookie_file_edit = QLineEdit()
        self.cookie_file_edit.setPlaceholderText("Netscape-format cookies.txt")
        cookie_browse_button = QPushButton("Browse…")
        cookie_browse_button.clicked.connect(self._browse_cookie_file)
        cookie_file_row = QHBoxLayout()
        cookie_file_row.addWidget(self.cookie_file_edit)
        cookie_file_row.addWidget(cookie_browse_button)
        self.cookie_file_widget = QWidget()
        self.cookie_file_widget.setLayout(cookie_file_row)
        self.cookie_file_row = auth_form.rowCount()
        auth_form.addRow("Cookie file", self.cookie_file_widget)

        self.auth_test_button = QPushButton("Test authentication")
        self.auth_test_button.setToolTip(
            "Fetch playlist metadata with the selected cookie settings without downloading media."
        )
        self.auth_status_label = QLabel()
        self.auth_status_label.setWordWrap(True)
        auth_form.addRow("", self.auth_test_button)
        auth_form.addRow("Status", self.auth_status_label)
        layout.addWidget(self.auth_group)

        actions = QHBoxLayout()
        self.fetch_button = QPushButton("Refresh playlist")
        self.download_button = QPushButton("Download new")
        self.retry_failed_checkbox = QCheckBox("Retry failed")
        self.retry_failed_checkbox.setChecked(True)
        self.retry_failed_checkbox.setToolTip("Include entries that failed in a previous download run.")
        self.trim_silence_checkbox = QCheckBox("Trim silence")
        self.trim_silence_checkbox.setToolTip(
            "Remove longer quiet sections from the beginning and end of downloaded audio."
        )
        self.cancel_button = QPushButton("Cancel")
        self.clear_history_button = QPushButton("Clear history")
        self.cancel_button.setEnabled(False)
        actions.addWidget(self.fetch_button)
        actions.addWidget(self.download_button)
        actions.addWidget(self.retry_failed_checkbox)
        actions.addWidget(self.trim_silence_checkbox)
        actions.addWidget(self.cancel_button)
        actions.addWidget(self.clear_history_button)
        actions.addStretch()
        layout.addLayout(actions)

        self.entries = QListWidget()
        self.entries.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.entries.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        layout.addWidget(QLabel("Playlist entries"))
        layout.addWidget(self.entries, stretch=3)

        layout.addWidget(QLabel("Logs"))
        log_search_row = QHBoxLayout()
        log_search_row.addWidget(QLabel("Search"))
        self.log_search = QLineEdit()
        self.log_search.setPlaceholderText("Filter logs by title, video ID, or error text")
        log_search_row.addWidget(self.log_search)
        self.clear_logs_button = QPushButton("Clear logs")
        log_search_row.addWidget(self.clear_logs_button)
        layout.addLayout(log_search_row)
        self.logs = QPlainTextEdit()
        self.logs.setReadOnly(True)
        self.logs.setMaximumBlockCount(2000)
        layout.addWidget(self.logs, stretch=2)

        self.statusBar().showMessage("Ready")

    def _connect_signals(self) -> None:
        self.auth_mode_combo.currentIndexChanged.connect(self._auth_settings_changed)
        self.auth_browser_combo.currentIndexChanged.connect(self._auth_settings_changed)
        self.auth_spec_edit.textChanged.connect(self._auth_settings_changed)
        self.cookie_file_edit.textChanged.connect(self._auth_settings_changed)
        self.auth_test_button.clicked.connect(self._test_authentication)
        self.retry_failed_checkbox.stateChanged.connect(self._retry_failed_changed)
        self.trim_silence_checkbox.stateChanged.connect(self._trim_silence_changed)
        self.playlist_combo.currentIndexChanged.connect(self._load_selected_playlist)
        self.save_button.clicked.connect(self._save_playlist)
        self.delete_button.clicked.connect(self._delete_selected_playlist)
        self.fetch_button.clicked.connect(self._fetch)
        self.download_button.clicked.connect(self._download)
        self.cancel_button.clicked.connect(self.manager.cancel)
        self.clear_history_button.clicked.connect(self._clear_history)
        self.entries.customContextMenuRequested.connect(self._show_entry_context_menu)
        self.log_search.textChanged.connect(self._refresh_logs)
        self.clear_logs_button.clicked.connect(self._clear_logs)
        self.manager.entries_ready.connect(self._show_entries)
        self.manager.status_changed.connect(self._update_status)
        self.manager.progress_changed.connect(self._update_progress)
        self.manager.log_message.connect(self._log)
        self.manager.error.connect(self._show_error)
        self.manager.busy_changed.connect(self._set_busy)
        self.manager.cache_cleared.connect(self._clear_entries)

    def _load_auth_preferences(self) -> None:
        mode_value = str(self.preferences.value("auth/mode", CookieMode.NONE.value))
        mode_index = self.auth_mode_combo.findData(mode_value)
        browser_value = str(self.preferences.value("auth/browser", "chrome"))
        browser_index = self.auth_browser_combo.findData(browser_value)

        controls = (
            self.auth_mode_combo,
            self.auth_browser_combo,
            self.auth_spec_edit,
            self.cookie_file_edit,
        )
        previous_signal_states = [control.blockSignals(True) for control in controls]
        try:
            self.auth_mode_combo.setCurrentIndex(mode_index if mode_index >= 0 else 0)
            self.auth_browser_combo.setCurrentIndex(browser_index if browser_index >= 0 else 0)
            self.auth_spec_edit.setText(str(self.preferences.value("auth/browser_spec", "")))
            self.cookie_file_edit.setText(str(self.preferences.value("auth/cookie_file", "")))
        finally:
            for control, previous_state in zip(controls, previous_signal_states):
                control.blockSignals(previous_state)
        self._update_auth_controls()
        self._apply_auth_settings()

    def _load_download_preferences(self) -> None:
        retry_failed = self._preference_bool("download/retry_failed", True)
        trim_silence = self._preference_bool("download/trim_silence", False)
        previous_retry_signal_state = self.retry_failed_checkbox.blockSignals(True)
        previous_trim_signal_state = self.trim_silence_checkbox.blockSignals(True)
        try:
            self.retry_failed_checkbox.setChecked(retry_failed)
            self.trim_silence_checkbox.setChecked(trim_silence)
        finally:
            self.retry_failed_checkbox.blockSignals(previous_retry_signal_state)
            self.trim_silence_checkbox.blockSignals(previous_trim_signal_state)

    def _preference_bool(self, key: str, default: bool) -> bool:
        value = self.preferences.value(key, default)
        if isinstance(value, bool):
            return value
        return str(value).strip().casefold() in {"1", "true", "yes", "on"}

    def _retry_failed_changed(self, state: int) -> None:
        self.preferences.setValue("download/retry_failed", bool(state))
        self.preferences.sync()

    def _trim_silence_changed(self, state: int) -> None:
        self.preferences.setValue("download/trim_silence", bool(state))
        self.preferences.sync()

    def _current_cookie_settings(self) -> CookieSettings:
        mode = CookieMode(str(self.auth_mode_combo.currentData()))
        if mode == CookieMode.BROWSER:
            browser = str(self.auth_browser_combo.currentData() or "chrome")
            value = self.auth_spec_edit.text().strip() or browser
            return CookieSettings(mode, value)
        if mode == CookieMode.FILE:
            return CookieSettings(mode, self.cookie_file_edit.text().strip())
        return CookieSettings()

    def _auth_settings_changed(self, *_args: object) -> None:
        self._update_auth_controls()
        self._apply_auth_settings()

    def _update_auth_controls(self) -> None:
        mode = CookieMode(str(self.auth_mode_combo.currentData()))
        browser_enabled = mode == CookieMode.BROWSER
        file_enabled = mode == CookieMode.FILE
        # Hide the complete form rows so their labels do not remain behind as
        # empty options when switching authentication modes.
        auth_form = self.auth_group.layout()
        assert isinstance(auth_form, QFormLayout)
        auth_form.setRowVisible(self.auth_browser_row, browser_enabled)
        auth_form.setRowVisible(self.cookie_file_row, file_enabled)

    def _apply_auth_settings(self) -> None:
        cookies = self._current_cookie_settings()
        self.manager.set_cookies(cookies)
        self.preferences.setValue("auth/mode", cookies.mode.value)
        self.preferences.setValue("auth/browser", str(self.auth_browser_combo.currentData() or "chrome"))
        self.preferences.setValue("auth/browser_spec", self.auth_spec_edit.text().strip())
        self.preferences.setValue("auth/cookie_file", self.cookie_file_edit.text().strip())
        self.preferences.sync()

        if cookies.mode == CookieMode.NONE:
            self.auth_status_label.setText("No cookies will be sent to yt-dlp.")
        elif cookies.mode == CookieMode.BROWSER:
            self.auth_status_label.setText(f"Using browser cookies: {cookies.value}")
        elif cookies.value:
            self.auth_status_label.setText(f"Using cookie file: {self.cookie_file_edit.text().strip()}")
        else:
            self.auth_status_label.setText("Choose a Netscape-format cookie file.")

    def _browse_cookie_file(self) -> None:
        filename = choose_file(
            self,
            "Choose cookies file",
            self.cookie_file_edit.text().strip(),
            "Netscape cookies (*.txt *.cookies);;All files (*)",
        )
        if filename:
            self.cookie_file_edit.setText(filename)

    def _test_authentication(self) -> None:
        url = self.url_edit.text().strip()
        if not url:
            self._show_error("Enter a playlist URL before testing authentication.")
            return
        self.manager.start_auth_test(url)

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
            self.manager.start_download(
                *inputs,
                retry_failed=self.retry_failed_checkbox.isChecked(),
                trim_silence=self.trim_silence_checkbox.isChecked(),
            )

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
            self.entry_rows.clear()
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
        self.entry_rows.clear()
        for entry in entries:
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, entry.video_id)
            row_widget = _EntryRowWidget(entry)
            item.setSizeHint(row_widget.sizeHint())
            self.entries.addItem(item)
            self.entries.setItemWidget(item, row_widget)
            self.entry_rows[entry.video_id] = row_widget
        self.statusBar().showMessage(f"Showing {len(self.entry_rows)} cached entries")

    @Slot(QPoint)
    def _show_entry_context_menu(self, position: QPoint) -> None:
        if self.manager.busy:
            return

        clicked_item = self.entries.itemAt(position)
        if clicked_item is None:
            return
        if not clicked_item.isSelected():
            self.entries.clearSelection()
            clicked_item.setSelected(True)

        selected_ids = self._selected_entry_ids()
        if not selected_ids:
            return

        menu = QMenu(self)
        mark_downloaded = menu.addAction("Mark as downloaded")
        mark_pending = menu.addAction("Mark as pending")
        action = menu.exec(self.entries.viewport().mapToGlobal(position))
        if action == mark_downloaded:
            self._mark_selected_entries(DownloadStatus.DOWNLOADED, selected_ids)
        elif action == mark_pending:
            self._mark_selected_entries(DownloadStatus.PENDING, selected_ids)

    def _selected_entry_ids(self) -> list[str]:
        return [
            str(item.data(Qt.ItemDataRole.UserRole))
            for item in self.entries.selectedItems()
            if item.data(Qt.ItemDataRole.UserRole)
        ]

    def _mark_selected_entries(self, status: DownloadStatus, video_ids: list[str]) -> None:
        playlist_id = self.playlist_combo.currentData()
        if not playlist_id:
            self._show_error("Select a saved playlist before changing entry statuses.")
            return
        self.manager.set_entry_status(str(playlist_id), video_ids, status)

    @Slot(str, str)
    def _update_status(self, video_id: str, status: str) -> None:
        row_widget = self.entry_rows.get(video_id)
        if row_widget:
            row_widget.set_status(status)

    @Slot(str, float)
    def _update_progress(self, video_id: str, percent: float) -> None:
        row_widget = self.entry_rows.get(video_id)
        if row_widget:
            row_widget.set_progress(percent)

    @Slot(str)
    def _log(self, message: str) -> None:
        self.log_lines.append(message)
        if len(self.log_lines) > 2000:
            del self.log_lines[:-2000]
        self._refresh_logs()

    @Slot()
    def _clear_logs(self) -> None:
        self.log_lines.clear()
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
        self.entry_rows.clear()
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
        self.auth_group.setEnabled(not busy)
        self.retry_failed_checkbox.setEnabled(not busy)
        self.trim_silence_checkbox.setEnabled(not busy)
        self.entries.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu if not busy else Qt.ContextMenuPolicy.NoContextMenu
        )
        if not busy:
            self._reload_saved_playlists()
        self.statusBar().showMessage("Working…" if busy else "Ready")
