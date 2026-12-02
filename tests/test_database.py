from pathlib import Path

from gigachad_downloader.core.database import CacheDatabase
from gigachad_downloader.core.models import DownloadStatus, PlaylistItem


def make_database(tmp_path: Path) -> CacheDatabase:
    database = CacheDatabase(tmp_path / "cache.sqlite3")
    database.initialize()
    return database


def test_upsert_does_not_duplicate_playlist_entries(tmp_path: Path) -> None:
    database = make_database(tmp_path)
    playlist = database.ensure_playlist("Ongaku", "https://example.test/playlist", str(tmp_path))
    entry = PlaylistItem("abc123", "https://example.test/watch?v=abc123", "Song", 0)

    database.upsert_items(playlist.playlist_id, [entry])
    database.upsert_items(playlist.playlist_id, [entry])

    rows = database.list_items(playlist.playlist_id)
    assert len(rows) == 1
    assert rows[0]["status"] == DownloadStatus.PENDING


def test_downloaded_status_survives_playlist_refresh(tmp_path: Path) -> None:
    database = make_database(tmp_path)
    playlist = database.ensure_playlist("Ongaku", "https://example.test/playlist", str(tmp_path))
    entry = PlaylistItem("abc123", "https://example.test/watch?v=abc123", "Old title", 0)

    database.upsert_items(playlist.playlist_id, [entry])
    database.mark_status(playlist.playlist_id, entry.video_id, DownloadStatus.DOWNLOADED)
    database.upsert_items(
        playlist.playlist_id,
        [PlaylistItem(entry.video_id, entry.url, "Updated title", 0)],
    )

    row = database.list_items(playlist.playlist_id)[0]
    assert row["status"] == DownloadStatus.DOWNLOADED
    assert row["title"] == "Updated title"
