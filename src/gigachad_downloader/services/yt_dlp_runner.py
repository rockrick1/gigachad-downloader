from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from pathlib import Path

from ..core.models import PlaylistItem, ToolPaths
from .auth import CookieSettings


ProgressCallback = Callable[[str, float, str], None]
LogCallback = Callable[[str], None]


class YtDlpError(RuntimeError):
    pass


class YtDlpRunner:
    def __init__(
        self,
        tools: ToolPaths,
        cookies: CookieSettings | None = None,
    ):
        self.tools = tools
        self.cookies = cookies or CookieSettings()

    def _auth_args(self) -> list[str]:
        return self.cookies.yt_dlp_args()

    def _runtime_args(self) -> list[str]:
        if self.tools.deno:
            return ["--js-runtimes", f"deno:{self.tools.deno}"]
        return []

    def fetch_playlist(self, playlist_url: str, log: LogCallback | None = None) -> list[PlaylistItem]:
        args = [
            self.tools.yt_dlp,
            "--flat-playlist",
            "--dump-single-json",
            "--no-warnings",
            "--skip-download",
            *self._auth_args(),
            *self._runtime_args(),
            playlist_url,
        ]
        result = subprocess.run(args, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            raise YtDlpError(self._error_message(result, "Playlist fetch failed"))

        if log and result.stderr.strip():
            log(result.stderr.strip())

        try:
            payload = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise YtDlpError(f"yt-dlp returned invalid JSON: {exc}") from exc

        entries = payload.get("entries") if isinstance(payload, dict) else None
        if not isinstance(entries, list):
            raise YtDlpError("yt-dlp response did not contain a playlist entries list")

        items: list[PlaylistItem] = []
        for position, entry in enumerate(reversed(entries)):
            if not isinstance(entry, dict):
                continue
            video_id = str(entry.get("id") or entry.get("url") or "").strip()
            if not video_id:
                continue
            url = str(entry.get("webpage_url") or entry.get("url") or "").strip()
            if not url.startswith(("http://", "https://")) and video_id:
                url = f"https://www.youtube.com/watch?v={video_id}"
            title = str(entry.get("title") or "Untitled")
            items.append(PlaylistItem(video_id, url, title, position))
        return items

    def download(
        self,
        item: PlaylistItem,
        output_dir: Path,
        *,
        progress: ProgressCallback | None = None,
        log: LogCallback | None = None,
    ) -> None:
        output_dir.mkdir(parents=True, exist_ok=True)
        output_template = output_dir / "%(title).200B [%(id)s].%(ext)s"
        args = [
            self.tools.yt_dlp,
            "--newline",
            "--no-warnings",
            "--no-playlist",
            "-x",
            "--audio-format",
            "mp3",
            "-o",
            str(output_template),
            *self._auth_args(),
            *self._runtime_args(),
        ]
        if self.tools.ffmpeg:
            args.extend(["--ffmpeg-location", str(Path(self.tools.ffmpeg).parent)])
        args.append(item.url)

        process = subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        assert process.stdout is not None
        for line in process.stdout:
            line = line.rstrip()
            if log and line:
                log(line)
            if progress:
                match = re.search(r"\[download\]\s+(\d+(?:\.\d+)?)%", line)
                if match:
                    progress(item.video_id, float(match.group(1)), line)

        return_code = process.wait()
        if return_code != 0:
            raise YtDlpError(f"Download failed with exit code {return_code}")

    @staticmethod
    def _error_message(result: subprocess.CompletedProcess[str], prefix: str) -> str:
        details = (result.stderr or result.stdout).strip()
        return f"{prefix}: {details or f'exit code {result.returncode}'}"
