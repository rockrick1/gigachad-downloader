from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal, Slot

from ..core.database import CacheDatabase
from ..core.models import DownloadStatus, Playlist, PlaylistItem
from .auth import CookieSettings
from .yt_dlp_runner import YtDlpCancelled, YtDlpError, YtDlpRunner


class WorkerSignals(QObject):
    finished = Signal()
    error = Signal(str)
    log = Signal(str)
    entries = Signal(object)
    status = Signal(str, str)
    progress = Signal(str, float)


class _Job(QRunnable):
    def __init__(self, work: Callable[[], None], signals: WorkerSignals):
        super().__init__()
        self.work = work
        self.signals = signals

    def run(self) -> None:
        try:
            self.work()
        except Exception as exc:  # noqa: BLE001 - forward job failures to the UI
            self.signals.error.emit(str(exc))
        finally:
            self.signals.finished.emit()


class DownloadManager(QObject):
    entries_ready = Signal(object)
    status_changed = Signal(str, str)
    progress_changed = Signal(str, float)
    log_message = Signal(str)
    error = Signal(str)
    busy_changed = Signal(bool)
    cache_cleared = Signal()

    def __init__(self, database: CacheDatabase, runner: YtDlpRunner):
        super().__init__()
        self.database = database
        self.runner = runner
        self.pool = QThreadPool.globalInstance()
        self._busy = False

    @property
    def busy(self) -> bool:
        return self._busy

    def start_fetch(self, name: str, url: str, download_dir: str) -> None:
        def work() -> None:
            playlist = self.database.ensure_playlist(name, url, download_dir)
            self.database.record_sync_started(playlist.playlist_id)
            try:
                items = self.runner.fetch_playlist(url, log=self._log_from(signals))
            except YtDlpCancelled:
                self.database.record_sync_result(
                    playlist.playlist_id,
                    success=False,
                    error="Playlist fetch cancelled",
                )
                signals.log.emit("Playlist fetch cancelled")
                return
            except YtDlpError as exc:
                failure = str(exc).strip() or "Unknown playlist fetch error"
                self.database.record_sync_result(playlist.playlist_id, success=False, error=failure)
                raise
            self.database.record_sync_result(playlist.playlist_id, success=True)
            self.database.upsert_items(playlist.playlist_id, items)
            signals.entries.emit(self.database.cached_items(playlist.playlist_id))

        signals = WorkerSignals()
        self._start_with_signals(work, signals)

    def start_download(
        self,
        name: str,
        url: str,
        download_dir: str,
        *,
        retry_failed: bool = True,
        trim_silence: bool = False,
    ) -> None:
        def work() -> None:
            playlist = self.database.ensure_playlist(name, url, download_dir)
            self.database.record_sync_started(playlist.playlist_id)
            try:
                items = self.runner.fetch_playlist(url, log=self._log_from(signals))
            except YtDlpCancelled:
                self.database.record_sync_result(
                    playlist.playlist_id,
                    success=False,
                    error="Download cancelled before entries started",
                )
                signals.log.emit("Download cancelled before entries started")
                return
            except YtDlpError as exc:
                failure = str(exc).strip() or "Unknown playlist fetch error"
                self.database.record_sync_result(playlist.playlist_id, success=False, error=failure)
                raise
            self.database.record_sync_result(playlist.playlist_id, success=True)
            self.database.upsert_items(playlist.playlist_id, items)
            signals.entries.emit(self.database.cached_items(playlist.playlist_id))
            for row in self.database.pending_items(playlist.playlist_id, retry_failed=retry_failed):
                if self.runner.cancellation_requested:
                    break

                item = PlaylistItem(row["video_id"], row["url"], row["title"], row["position"])
                signals.status.emit(item.video_id, DownloadStatus.DOWNLOADING.value)
                self.database.mark_status(playlist.playlist_id, item.video_id, DownloadStatus.DOWNLOADING)
                try:
                    self.runner.download(
                        item,
                        Path(download_dir),
                        progress=lambda video_id, percent, _message: signals.progress.emit(video_id, percent),
                        log=self._log_from(signals),
                        trim_silence=trim_silence,
                    )
                except YtDlpCancelled:
                    self.database.mark_status(playlist.playlist_id, item.video_id, DownloadStatus.PENDING)
                    signals.status.emit(item.video_id, DownloadStatus.PENDING.value)
                    signals.log.emit(f"Cancelled: {item.title}")
                    break
                except YtDlpError as exc:
                    failure = str(exc).strip() or "Unknown yt-dlp error"
                    self.database.mark_status(
                        playlist.playlist_id,
                        item.video_id,
                        DownloadStatus.FAILED,
                        error=failure,
                    )
                    signals.status.emit(item.video_id, DownloadStatus.FAILED.value)
                    signals.log.emit(f"FAILED [{item.video_id}] {item.title}: {failure}")
                    continue
                self.database.mark_status(playlist.playlist_id, item.video_id, DownloadStatus.DOWNLOADED)
                signals.status.emit(item.video_id, DownloadStatus.DOWNLOADED.value)

        signals = WorkerSignals()
        self._start_with_signals(work, signals)

    def start_auth_test(self, url: str) -> None:
        def work() -> None:
            try:
                items = self.runner.fetch_playlist(url, log=self._log_from(signals))
            except YtDlpCancelled:
                signals.log.emit("Authentication test cancelled")
                return
            signals.log.emit(
                f"Authentication test succeeded: yt-dlp read {len(items)} playlist entries."
            )

        signals = WorkerSignals()
        self._start_with_signals(work, signals)

    def _start_with_signals(self, work: Callable[[], None], signals: WorkerSignals) -> None:
        if self._busy:
            return
        self.runner.reset_cancellation()
        self._busy = True
        self.busy_changed.emit(True)
        signals.finished.connect(self._job_finished, Qt.QueuedConnection)
        signals.error.connect(self._forward_error, Qt.QueuedConnection)
        signals.log.connect(self._forward_log, Qt.QueuedConnection)
        signals.entries.connect(self._forward_entries, Qt.QueuedConnection)
        signals.status.connect(self._forward_status, Qt.QueuedConnection)
        signals.progress.connect(self._forward_progress, Qt.QueuedConnection)
        self.pool.start(_Job(work, signals))

    def cancel(self) -> None:
        if not self._busy:
            return
        self.log_message.emit("Cancellation requested…")
        self.runner.cancel()

    def set_cookies(self, cookies: CookieSettings) -> None:
        self.runner.set_cookies(cookies)

    def set_entry_status(
        self,
        playlist_id: str,
        video_ids: list[str],
        status: DownloadStatus,
    ) -> int:
        if self._busy:
            self.log_message.emit("Finish or cancel the current operation before changing entry statuses.")
            return 0

        count = self.database.mark_statuses(playlist_id, video_ids, status)
        if count:
            self.entries_ready.emit(self.database.cached_items(playlist_id))
            self.log_message.emit(f"Marked {count} entries as {status.value}.")
        return count

    def clear_playlist_cache(self, url: str) -> None:
        if self._busy:
            self.log_message.emit("Finish or cancel the current operation before clearing history.")
            return

        playlist = self.database.find_playlist(url)
        if playlist is None:
            self.log_message.emit("No cached history found for this playlist.")
            return

        count = self.database.clear_playlist_history(playlist.playlist_id)
        self.cache_cleared.emit()
        self.log_message.emit(
            f"Cleared {count} cached entries for {playlist.name}. Downloaded files were not deleted."
        )

    def save_playlist(self, name: str, url: str, download_dir: str) -> Playlist | None:
        if self._busy:
            self.log_message.emit("Finish or cancel the current operation before saving a playlist.")
            return None
        return self.database.ensure_playlist(name, url, download_dir)

    def delete_playlist(self, playlist_id: str) -> bool:
        if self._busy:
            self.log_message.emit("Finish or cancel the current operation before deleting a playlist.")
            return False

        playlist = self.database.get_playlist(playlist_id)
        if playlist is None:
            return False
        deleted = self.database.delete_playlist(playlist_id)
        if deleted:
            self.log_message.emit(
                f"Deleted saved playlist {playlist.name}. Downloaded files were not deleted."
            )
        return deleted

    @staticmethod
    def _log_from(signals: WorkerSignals) -> Callable[[str], None]:
        return signals.log.emit

    @Slot(str)
    def _forward_error(self, message: str) -> None:
        self.error.emit(message)

    @Slot(str)
    def _forward_log(self, message: str) -> None:
        self.log_message.emit(message)

    @Slot(object)
    def _forward_entries(self, entries: object) -> None:
        self.entries_ready.emit(entries)

    @Slot(str, str)
    def _forward_status(self, video_id: str, status: str) -> None:
        self.status_changed.emit(video_id, status)

    @Slot(str, float)
    def _forward_progress(self, video_id: str, percent: float) -> None:
        self.progress_changed.emit(video_id, percent)

    @Slot()
    def _job_finished(self) -> None:
        self._busy = False
        self.busy_changed.emit(False)
