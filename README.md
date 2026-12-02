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

Update the developer tool bundle with:

```bash
python3 scripts/update_tools.py
```

Use `--dry-run` to inspect the releases without changing files, or `--channel nightly` to use the yt-dlp nightly channel.

The application looks for `yt-dlp`, `ffmpeg`, `ffprobe`, and `deno` on `PATH` first, then falls back to the platform-specific `tools/` directory. Set `GIGACHAD_TOOLS_DIR` to explicitly prefer a custom tool directory. The exact per-platform tool layout is documented in `tools/README.md`.

Developer tool maintenance is documented in [docs/developer-tools.md](docs/developer-tools.md).

## Saved playlists

Use the `Save` button to keep a playlist name, URL, and download folder in the local SQLite database. Select it from the `Saved playlist` dropdown on later runs; the fields are restored automatically.

- `Refresh playlist` fetches the current playlist entries without downloading them.
- `Download new` refreshes the playlist and downloads only pending or failed entries.
- `Retry failed` controls whether entries from previous failed runs are attempted again.
- `Trim silence` removes longer quiet sections from the beginning and end of newly downloaded audio.
- `Clear history` removes the cached download history but does not delete media files.
- `Delete` removes the saved playlist and its cached entries but does not delete media files.

The database is stored at `~/.local/share/gigachad-downloader/cache.sqlite3` on Linux and under `%APPDATA%\\gigachad-downloader\\cache.sqlite3` on Windows.

## Authentication

The `Authentication` section supports two ways to provide YouTube session cookies:

- `Browser cookies` reads the selected browser profile through yt-dlp. Leave the advanced browser spec empty for the default profile, or use values such as `chrome:Default` when a specific profile/keyring is needed.
- `Cookie file` accepts a Netscape-format `cookies.txt` file. The application stores only its path, not the cookie contents.

The selected authentication mode is persisted in the application settings and is applied to both playlist refreshes and downloads. `Test authentication` fetches playlist metadata without downloading media. Do not commit cookie files or browser profile data to the repository.

The app also enables yt-dlp's external YouTube EJS challenge solver when Deno is available. yt-dlp downloads the matching solver from the official `yt-dlp/ejs` GitHub release when needed, so the first YouTube operation requires network access in addition to YouTube access.
