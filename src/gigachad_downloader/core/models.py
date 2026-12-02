from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class DownloadStatus(StrEnum):
    PENDING = "pending"
    DOWNLOADING = "downloading"
    DOWNLOADED = "downloaded"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class PlaylistItem:
    video_id: str
    url: str
    title: str
    position: int
    status: DownloadStatus = DownloadStatus.PENDING
    error: str | None = None


@dataclass(frozen=True, slots=True)
class Playlist:
    playlist_id: str
    name: str
    url: str
    download_dir: str
    last_sync_at: str | None = None
    last_success_at: str | None = None
    last_sync_error: str | None = None


@dataclass(frozen=True, slots=True)
class DownloadProgress:
    video_id: str
    percent: float
    message: str = ""


@dataclass(frozen=True, slots=True)
class ToolPaths:
    yt_dlp: str
    ffmpeg: str | None = None
    ffprobe: str | None = None
    deno: str | None = None
