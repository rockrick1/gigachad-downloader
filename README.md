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
