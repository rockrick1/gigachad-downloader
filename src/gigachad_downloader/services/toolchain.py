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


def _find(tool_dir: Path, names: list[str], *, prefer_tool_dir: bool = False) -> str | None:
    def find_in_tool_dir() -> str | None:
        for name in names:
            candidate = tool_dir / name
            if candidate.is_file():
                return str(candidate)
        return None

    if prefer_tool_dir:
        configured_tool = find_in_tool_dir()
        if configured_tool:
            return configured_tool

    for name in names:
        resolved = shutil.which(name)
        if resolved:
            return resolved

    return find_in_tool_dir()


def resolve_toolchain(project_root: Path | None = None) -> ToolPaths:
    project_root = project_root or Path(__file__).resolve().parents[3]
    configured_tool_dir = os.environ.get("GIGACHAD_TOOLS_DIR")
    tool_dir = Path(configured_tool_dir or project_root / "tools" / _platform_dir())
    prefer_tool_dir = bool(configured_tool_dir)
    executable_suffix = ".exe" if sys.platform == "win32" else ""

    yt_dlp = _find(
        tool_dir,
        [f"yt-dlp{executable_suffix}", "yt-dlp"],
        prefer_tool_dir=prefer_tool_dir,
    )
    if not yt_dlp:
        raise ToolchainError(
            "yt-dlp was not found. Put it in "
            f"{tool_dir} or install it on PATH. See tools/README.md."
        )

    return ToolPaths(
        yt_dlp=yt_dlp,
        ffmpeg=_find(
            tool_dir,
            [f"ffmpeg{executable_suffix}", "ffmpeg"],
            prefer_tool_dir=prefer_tool_dir,
        ),
        ffprobe=_find(
            tool_dir,
            [f"ffprobe{executable_suffix}", "ffprobe"],
            prefer_tool_dir=prefer_tool_dir,
        ),
        deno=_find(
            tool_dir,
            [f"deno{executable_suffix}", "deno"],
            prefer_tool_dir=prefer_tool_dir,
        ),
    )
