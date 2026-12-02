from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import threading
from collections import deque
from collections.abc import Callable
from pathlib import Path

from ..core.models import PlaylistItem, ToolPaths
from .auth import CookieSettings


ProgressCallback = Callable[[str, float, str], None]
LogCallback = Callable[[str], None]

# Conservative defaults: remove only half a second or more of audio below
# -50 dB at the beginning and end, while preserving up to one second around
# each detected boundary so quiet fades are not cut into.
SILENCE_REMOVAL_FILTER = (
    "silenceremove="
    "start_periods=1:start_duration=0.5:start_threshold=-50dB:start_silence=1:"
    "stop_periods=1:stop_duration=0.5:stop_threshold=-50dB:stop_silence=1"
)


class YtDlpError(RuntimeError):
    pass


class YtDlpCancelled(YtDlpError):
    pass


class YtDlpRunner:
    def __init__(
        self,
        tools: ToolPaths,
        cookies: CookieSettings | None = None,
    ):
        self.tools = tools
        self.cookies = cookies or CookieSettings()
        self._cancel_requested = threading.Event()
        self._process_lock = threading.Lock()
        self._current_process: subprocess.Popen[str] | None = None

    def set_cookies(self, cookies: CookieSettings) -> None:
        self.cookies = cookies

    @property
    def cancellation_requested(self) -> bool:
        return self._cancel_requested.is_set()

    def reset_cancellation(self) -> None:
        self._cancel_requested.clear()

    def cancel(self) -> None:
        """Request cancellation and terminate the active yt-dlp process."""
        self._cancel_requested.set()
        with self._process_lock:
            process = self._current_process
        self._terminate_process(process)

    def _auth_args(self) -> list[str]:
        return self.cookies.yt_dlp_args()

    def _runtime_args(self) -> list[str]:
        if self.tools.deno:
            return [
                "--js-runtimes",
                f"deno:{self.tools.deno}",
                # yt-dlp's standalone binary does not include the external
                # YouTube EJS challenge solver. Allow it to fetch the
                # version-matched solver from the official yt-dlp/ejs release.
                "--remote-components",
                "ejs:github",
            ]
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
        process = self._spawn(args, capture_stderr=True)
        try:
            stdout, stderr = process.communicate()
            return_code = process.returncode
        finally:
            self._clear_process(process)

        if self.cancellation_requested and return_code != 0:
            raise YtDlpCancelled("Playlist fetch cancelled")
        if return_code != 0:
            raise YtDlpError(self._error_message(stdout, stderr, return_code, "Playlist fetch failed"))

        if log and stderr.strip():
            log(stderr.strip())

        try:
            payload = json.loads(stdout)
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
        trim_silence: bool = False,
    ) -> None:
        output_dir.mkdir(parents=True, exist_ok=True)
        output_template = output_dir / "%(title).200B.%(ext)s"
        args = [
            self.tools.yt_dlp,
            "--newline",
            "--no-warnings",
            "--no-playlist",
            # Cache state decides whether an item is pending. If it is being
            # downloaded, an existing same-name output must be replaced.
            "--force-overwrites",
            # Some videos/clients do not expose yt-dlp's preferred default
            # combination. Prefer an audio-only stream, but fall back to the
            # best available stream so -x can still extract MP3 audio.
            "--format",
            "bestaudio/best",
            "-x",
            "--audio-format",
            "mp3",
            "-o",
            str(output_template),
            *self._auth_args(),
            *self._runtime_args(),
        ]
        if trim_silence:
            args.extend(
                [
                    "--postprocessor-args",
                    f"ExtractAudio+ffmpeg:-af {SILENCE_REMOVAL_FILTER}",
                ]
            )
        if self.tools.ffmpeg:
            args.extend(["--ffmpeg-location", str(Path(self.tools.ffmpeg).parent)])
        args.append(item.url)

        process = self._spawn(args, capture_stderr=False)
        output_tail: deque[str] = deque(maxlen=20)
        try:
            assert process.stdout is not None
            for line in process.stdout:
                line = line.rstrip()
                if log and line:
                    log(line)
                if line:
                    output_tail.append(line)
                if progress:
                    match = re.search(r"\[download\]\s+(\d+(?:\.\d+)?)%", line)
                    if match:
                        progress(item.video_id, float(match.group(1)), line)

            return_code = process.wait()
        finally:
            self._clear_process(process)
        if self.cancellation_requested and return_code != 0:
            raise YtDlpCancelled("Download cancelled")
        if return_code != 0:
            details = "\n".join(output_tail)
            suffix = f":\n{details}" if details else ""
            raise YtDlpError(f"Download failed with exit code {return_code}{suffix}")

    def _spawn(self, args: list[str], *, capture_stderr: bool) -> subprocess.Popen[str]:
        process = subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE if capture_stderr else subprocess.STDOUT,
            text=True,
            bufsize=1,
            start_new_session=os.name != "nt",
        )
        with self._process_lock:
            self._current_process = process
        # Handle a cancel request that arrived between the caller's check and
        # Popen() assigning the new process as the active one.
        if self.cancellation_requested:
            self._terminate_process(process)
        return process

    def _terminate_process(self, process: subprocess.Popen[str] | None) -> None:
        if not process or process.poll() is not None:
            return

        try:
            if os.name == "nt":
                process.terminate()
            else:
                os.killpg(os.getpgid(process.pid), signal.SIGTERM)
        except (OSError, ProcessLookupError):
            # The process may have exited between poll() and termination.
            pass

    def _clear_process(self, process: subprocess.Popen[str]) -> None:
        with self._process_lock:
            if self._current_process is process:
                self._current_process = None

    @staticmethod
    def _error_message(stdout: str, stderr: str, return_code: int, prefix: str) -> str:
        details = (stderr or stdout).strip()
        return f"{prefix}: {details or f'exit code {return_code}'}"
