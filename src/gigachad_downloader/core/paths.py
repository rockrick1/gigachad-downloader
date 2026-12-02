from __future__ import annotations

import os
import sys
from pathlib import Path


APP_NAME = "gigachad-downloader"


def app_data_dir() -> Path:
    """Return a platform-appropriate directory for mutable app data."""
    if sys.platform == "win32":
        root = Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming"))
    elif sys.platform == "darwin":
        root = Path.home() / "Library/Application Support"
    else:
        root = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))

    result = root / APP_NAME
    result.mkdir(parents=True, exist_ok=True)
    return result


def database_path() -> Path:
    return app_data_dir() / "cache.sqlite3"
