from __future__ import annotations

import hashlib
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Iterable
from urllib.parse import parse_qs, urlencode, urlsplit

from .models import DownloadStatus, Playlist, PlaylistItem


def _now() -> str:
    return datetime.now(UTC).isoformat()


def normalize_playlist_url(url: str) -> str:
    """Return one stable URL for common YouTube playlist URL variants."""
    value = url.strip()
    parsed = urlsplit(value)
    hostname = (parsed.hostname or "").lower()
    query = parse_qs(parsed.query)
    playlist_id = query.get("list", [None])[0]
    is_youtube = hostname == "youtu.be" or hostname == "youtube.com" or hostname.endswith(".youtube.com")
    if is_youtube and playlist_id:
        return f"https://www.youtube.com/playlist?{urlencode({'list': playlist_id})}"
    return value


def playlist_id_for_url(url: str) -> str:
    normalized_url = normalize_playlist_url(url)
    return hashlib.sha256(normalized_url.encode("utf-8")).hexdigest()[:24]


class CacheDatabase:
    """Small SQLite repository with transaction boundaries around mutations."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 5000")
        return connection

    def initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                PRAGMA user_version = 1;

                CREATE TABLE IF NOT EXISTS playlists (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    url TEXT NOT NULL UNIQUE,
                    download_dir TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS videos (
                    playlist_id TEXT NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
                    video_id TEXT NOT NULL,
                    url TEXT NOT NULL,
                    title TEXT NOT NULL,
                    position INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    output_path TEXT,
                    error TEXT,
                    created_at TEXT NOT NULL,
                    downloaded_at TEXT,
                    PRIMARY KEY (playlist_id, video_id)
                );

                CREATE INDEX IF NOT EXISTS videos_by_status
                    ON videos (playlist_id, status, position);
                """
            )
            connection.execute(
                """
                UPDATE videos
                SET status = ?, error = ?, downloaded_at = NULL
                WHERE status = ?
                """,
                (
                    DownloadStatus.PENDING,
                    "Previous download was interrupted",
                    DownloadStatus.DOWNLOADING,
                ),
            )

    def ensure_playlist(self, name: str, url: str, download_dir: str) -> Playlist:
        normalized_url = normalize_playlist_url(url)
        playlist_id = playlist_id_for_url(normalized_url)
        playlist_name = name.strip() or "Untitled playlist"
        timestamp = _now()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO playlists (id, name, url, download_dir, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(url) DO UPDATE SET
                    name = excluded.name,
                    download_dir = excluded.download_dir,
                    updated_at = excluded.updated_at
                """,
                (playlist_id, playlist_name, normalized_url, download_dir, timestamp, timestamp),
            )
        return Playlist(playlist_id, playlist_name, normalized_url, download_dir)

    def find_playlist(self, url: str) -> Playlist | None:
        normalized_url = normalize_playlist_url(url)
        with self._connect() as connection:
            row = connection.execute(
                "SELECT id, name, url, download_dir FROM playlists WHERE url = ?",
                (normalized_url,),
            ).fetchone()
        if row is None:
            return None
        return Playlist(row["id"], row["name"], row["url"], row["download_dir"])

    def upsert_items(self, playlist_id: str, items: Iterable[PlaylistItem]) -> None:
        timestamp = _now()
        with self._connect() as connection:
            connection.executemany(
                """
                INSERT INTO videos
                    (playlist_id, video_id, url, title, position, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(playlist_id, video_id) DO UPDATE SET
                    url = excluded.url,
                    title = CASE
                        WHEN excluded.title != '' THEN excluded.title
                        ELSE videos.title
                    END,
                    position = excluded.position
                """,
                [
                    (playlist_id, item.video_id, item.url, item.title, item.position, DownloadStatus.PENDING, timestamp)
                    for item in items
                ],
            )

    def list_items(self, playlist_id: str) -> list[sqlite3.Row]:
        with self._connect() as connection:
            return connection.execute(
                "SELECT * FROM videos WHERE playlist_id = ? ORDER BY position ASC",
                (playlist_id,),
            ).fetchall()

    def pending_items(self, playlist_id: str) -> list[sqlite3.Row]:
        with self._connect() as connection:
            return connection.execute(
                """
                SELECT * FROM videos
                WHERE playlist_id = ? AND status IN (?, ?)
                ORDER BY position ASC
                """,
                (playlist_id, DownloadStatus.PENDING, DownloadStatus.FAILED),
            ).fetchall()

    def clear_playlist_history(self, playlist_id: str) -> int:
        """Delete cached entry history without deleting downloaded files."""
        with self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM videos WHERE playlist_id = ?",
                (playlist_id,),
            )
            return cursor.rowcount

    def mark_status(
        self,
        playlist_id: str,
        video_id: str,
        status: DownloadStatus,
        *,
        output_path: str | None = None,
        error: str | None = None,
    ) -> None:
        downloaded_at = _now() if status == DownloadStatus.DOWNLOADED else None
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE videos
                SET status = ?, output_path = COALESCE(?, output_path), error = ?, downloaded_at = ?
                WHERE playlist_id = ? AND video_id = ?
                """,
                (status, output_path, error, downloaded_at, playlist_id, video_id),
            )
