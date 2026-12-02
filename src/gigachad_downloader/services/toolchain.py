from __future__ import annotations

import os
import platform
import shutil
import sys
from pathlib import Path

from ..core.models import ToolPaths


class ToolchainError(RuntimeError):
    pass


def _platform_dir() -> str:
    system = {
        "linux": "linux",
        "win32": "windows",
        "darwin": "macos",
    }.get(sys.platform, sys.platform)
    machine_name = platform.machine().lower()
    machine = "x86_64" if machine_name in {"x86_64", "amd64"} else machine_name
    return f"{system}-{machine}"


def _find(tool_dir: Path, names: list[str]) -> str | None:
    for name in names:
        candidate = tool_dir / name
        if candidate.is_file():
            return str(candidate)
        resolved = shutil.which(name)
        if resolved:
            return resolved
    return None


def resolve_toolchain(project_root: Path | None = None) -> ToolPaths:
    project_root = project_root or Path(__file__).resolve().parents[3]
    tool_dir = Path(os.environ.get("GIGACHAD_TOOLS_DIR", project_root / "tools" / _platform_dir()))
    executable_suffix = ".exe" if sys.platform == "win32" else ""

    yt_dlp = _find(tool_dir, [f"yt-dlp{executable_suffix}", "yt-dlp"])
    if not yt_dlp:
        raise ToolchainError(
            "yt-dlp was not found. Put it in "
            f"{tool_dir} or install it on PATH. See tools/README.md."
        )

    return ToolPaths(
        yt_dlp=yt_dlp,
        ffmpeg=_find(tool_dir, [f"ffmpeg{executable_suffix}", "ffmpeg"]),
        ffprobe=_find(tool_dir, [f"ffprobe{executable_suffix}", "ffprobe"]),
        deno=_find(tool_dir, [f"deno{executable_suffix}", "deno"]),
    )
