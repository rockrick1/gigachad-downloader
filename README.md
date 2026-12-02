# Gigachad Downloader

A Linux-first, Windows-compatible desktop downloader for YouTube playlists.

The project is intentionally split into a framework-independent core, external-tool services, and a PySide6 UI:

- `core/` contains models, paths, and the SQLite cache.
- `services/` contains yt-dlp/toolchain integration and the sequential download manager.
- `ui/` contains the graphical interface only.

The old Godot implementation lives in the sibling `gigachad-downloader` directory and is kept as reference material. This project does not copy its Godot assets or `.godot` state.

## Development setup

Linux/macOS:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m gigachad_downloader
```

Windows PowerShell:

```powershell
py -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m gigachad_downloader
```

Run tests with:

```bash
python -m pytest
```

The application looks for `yt-dlp`, `ffmpeg`, `ffprobe`, and `deno` in `tools/` first and then on `PATH`. The exact per-platform tool layout is documented in `tools/README.md`.

## Saved playlists

Use the `Save` button to keep a playlist name, URL, and download folder in the local SQLite database. Select it from the `Saved playlist` dropdown on later runs; the fields are restored automatically.

- `Refresh playlist` fetches the current playlist entries without downloading them.
- `Download new` refreshes the playlist and downloads only pending or failed entries.
- `Clear history` removes the cached download history but does not delete media files.
- `Delete` removes the saved playlist and its cached entries but does not delete media files.

The database is stored at `~/.local/share/gigachad-downloader/cache.sqlite3` on Linux and under `%APPDATA%\\gigachad-downloader\\cache.sqlite3` on Windows.
