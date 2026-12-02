from pathlib import Path

from gigachad_downloader.core.database import CacheDatabase, normalize_playlist_url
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
    cached_item = database.cached_items(playlist.playlist_id)[0]
    assert cached_item.status == DownloadStatus.DOWNLOADED


def test_pending_items_can_skip_failed_entries(tmp_path: Path) -> None:
    database = make_database(tmp_path)
    playlist = database.ensure_playlist("Ongaku", "https://example.test/playlist", str(tmp_path))
    entries = [
        PlaylistItem("pending", "https://example.test/watch?v=pending", "Pending", 0),
        PlaylistItem("failed", "https://example.test/watch?v=failed", "Failed", 1),
    ]
    database.upsert_items(playlist.playlist_id, entries)
    database.mark_status(playlist.playlist_id, "failed", DownloadStatus.FAILED, error="test failure")

    retry_ids = [row["video_id"] for row in database.pending_items(playlist.playlist_id)]
    pending_only_ids = [
        row["video_id"]
        for row in database.pending_items(playlist.playlist_id, retry_failed=False)
    ]

    assert retry_ids == ["pending", "failed"]
    assert pending_only_ids == ["pending"]


def test_mark_statuses_updates_selected_entries(tmp_path: Path) -> None:
    database = make_database(tmp_path)
    playlist = database.ensure_playlist("Ongaku", "https://example.test/playlist", str(tmp_path))
    entries = [
        PlaylistItem("one", "https://example.test/watch?v=one", "One", 0),
        PlaylistItem("two", "https://example.test/watch?v=two", "Two", 1),
        PlaylistItem("three", "https://example.test/watch?v=three", "Three", 2),
    ]
    database.upsert_items(playlist.playlist_id, entries)

    assert database.mark_statuses(
        playlist.playlist_id,
        ["one", "three", "three"],
        DownloadStatus.DOWNLOADED,
    ) == 2

    rows = {row["video_id"]: row for row in database.list_items(playlist.playlist_id)}
    assert rows["one"]["status"] == DownloadStatus.DOWNLOADED
    assert rows["two"]["status"] == DownloadStatus.PENDING
    assert rows["three"]["status"] == DownloadStatus.DOWNLOADED


def test_youtube_playlist_url_variants_share_one_playlist_id(tmp_path: Path) -> None:
    database = make_database(tmp_path)
    first = database.ensure_playlist(
        "Ongaku",
        "https://www.youtube.com/watch?v=abc123&list=PL_TEST&si=tracking",
        str(tmp_path),
    )
    second = database.ensure_playlist(
        "Ongaku renamed",
        "https://www.youtube.com/playlist?list=PL_TEST",
        str(tmp_path),
    )

    assert normalize_playlist_url(first.url) == "https://www.youtube.com/playlist?list=PL_TEST"
    assert first.playlist_id == second.playlist_id
    assert second.name == "Ongaku renamed"


def test_initialize_recovers_interrupted_downloads(tmp_path: Path) -> None:
    database = make_database(tmp_path)
    playlist = database.ensure_playlist("Ongaku", "https://example.test/playlist", str(tmp_path))
    entry = PlaylistItem("abc123", "https://example.test/watch?v=abc123", "Song", 0)
    database.upsert_items(playlist.playlist_id, [entry])
    database.mark_status(playlist.playlist_id, entry.video_id, DownloadStatus.DOWNLOADING)

    database.initialize()

    row = database.list_items(playlist.playlist_id)[0]
    assert row["status"] == DownloadStatus.PENDING
    assert row["error"] == "Previous download was interrupted"


def test_clear_playlist_history_keeps_playlist_metadata(tmp_path: Path) -> None:
    database = make_database(tmp_path)
    playlist = database.ensure_playlist("Ongaku", "https://example.test/playlist", str(tmp_path))
    database.upsert_items(
        playlist.playlist_id,
        [PlaylistItem("abc123", "https://example.test/watch?v=abc123", "Song", 0)],
    )

    assert database.clear_playlist_history(playlist.playlist_id) == 1
    assert database.list_items(playlist.playlist_id) == []
    assert database.find_playlist(playlist.url) == playlist
