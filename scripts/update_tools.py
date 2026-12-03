#!/usr/bin/env python3
"""Update the developer-only yt-dlp and Deno tool bundle."""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any


GITHUB_API = "https://api.github.com"
USER_AGENT = "gigachad-downloader-tool-updater/0.1"
SUPPORTED_TARGETS = (
    "linux-x86_64",
    "linux-aarch64",
    "windows-x86_64",
    "windows-aarch64",
    "macos-x86_64",
    "macos-aarch64",
)


class UpdaterError(RuntimeError):
    pass


def platform_target(target: str | None = None) -> tuple[str, str, str]:
    if target:
        try:
            system, machine = target.split("-", 1)
        except ValueError as exc:
            raise UpdaterError(f"Invalid target {target!r}") from exc
        if target not in SUPPORTED_TARGETS:
            raise UpdaterError(
                f"Unsupported target {target!r}; choose one of: {', '.join(SUPPORTED_TARGETS)}"
            )
        return target, system, machine

    system = {
        "linux": "linux",
        "win32": "windows",
        "darwin": "macos",
    }.get(sys.platform)
    machine = {
        "x86_64": "x86_64",
        "amd64": "x86_64",
        "aarch64": "aarch64",
        "arm64": "aarch64",
    }.get(platform.machine().lower())
    if not system or not machine:
        raise UpdaterError(f"Unsupported platform: {sys.platform}/{platform.machine()}")
    return f"{system}-{machine}", system, machine


def github_json(url: str) -> dict[str, Any]:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.load(response)
    except urllib.error.HTTPError as exc:
        raise UpdaterError(f"GitHub request failed ({exc.code}): {url}") from exc
    except urllib.error.URLError as exc:
        raise UpdaterError(f"Could not reach GitHub: {exc.reason}") from exc
    if not isinstance(payload, dict):
        raise UpdaterError(f"Unexpected GitHub response: {url}")
    return payload


def release(repo: str, channel: str) -> dict[str, Any]:
    if channel == "stable":
        endpoint = f"{GITHUB_API}/repos/{repo}/releases/latest"
    else:
        endpoint = f"{GITHUB_API}/repos/{repo}/releases/tags/{channel}"
    return github_json(endpoint)


def release_asset(release_data: dict[str, Any], filename: str) -> dict[str, Any]:
    assets = release_data.get("assets")
    if not isinstance(assets, list):
        raise UpdaterError("The GitHub release did not contain downloadable assets")
    for asset in assets:
        if isinstance(asset, dict) and asset.get("name") == filename:
            return asset
    available = ", ".join(
        str(asset.get("name")) for asset in assets if isinstance(asset, dict) and asset.get("name")
    )
    raise UpdaterError(f"Asset {filename!r} was not found. Available assets: {available}")


def download(url: str, directory: Path, prefix: str) -> Path:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    temporary_path: Path | None = None
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                prefix=f".{prefix}.",
                suffix=".download",
                dir=directory,
                delete=False,
            ) as temporary_file:
                temporary_path = Path(temporary_file.name)
                shutil.copyfileobj(response, temporary_file)
                temporary_file.flush()
                os.fsync(temporary_file.fileno())
    except urllib.error.HTTPError as exc:
        raise UpdaterError(f"Download failed ({exc.code}): {url}") from exc
    except urllib.error.URLError as exc:
        raise UpdaterError(f"Download failed: {exc.reason}") from exc
    except OSError as exc:
        raise UpdaterError(f"Could not write downloaded file: {exc}") from exc
    return temporary_path


def install_file(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        source.chmod(source.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    os.replace(source, destination)


def install_zip_member(archive: Path, destination: Path, member_name: str) -> None:
    temporary_path: Path | None = None
    try:
        with zipfile.ZipFile(archive) as zip_file:
            member = next(
                (info for info in zip_file.infolist() if Path(info.filename).name == member_name),
                None,
            )
            if member is None:
                raise UpdaterError(f"Archive did not contain {member_name}")
            destination.parent.mkdir(parents=True, exist_ok=True)
            with zip_file.open(member) as source:
                with tempfile.NamedTemporaryFile(
                    mode="wb",
                    prefix=f".{destination.name}.",
                    suffix=".download",
                    dir=destination.parent,
                    delete=False,
                ) as temporary_file:
                    temporary_path = Path(temporary_file.name)
                    shutil.copyfileobj(source, temporary_file)
                    temporary_file.flush()
                    os.fsync(temporary_file.fileno())
        install_file(temporary_path, destination)
        temporary_path = None
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def version_of(path: Path) -> str:
    try:
        completed = subprocess.run(
            [str(path), "--version"],
            capture_output=True,
            text=True,
            check=False,
            timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "unavailable"
    first_line = (completed.stdout or completed.stderr).strip().splitlines()
    return first_line[0] if first_line else "unavailable"


def update_yt_dlp(destination: Path, channel: str, dry_run: bool, system: str) -> None:
    repo = "yt-dlp/yt-dlp" if channel == "stable" else "yt-dlp/yt-dlp-nightly-builds"
    # Both repositories expose their current build through /releases/latest;
    # the nightly repository does not use a literal "nightly" tag.
    release_data = release(repo, "stable")
    filename = "yt-dlp.exe" if system == "windows" else "yt-dlp"
    asset = release_asset(release_data, filename)
    tag = release_data.get("tag_name", "unknown")
    print(f"yt-dlp: {version_of(destination) if destination.exists() else 'not installed'} -> {tag}")
    if dry_run:
        return
    temporary_path = download(str(asset["browser_download_url"]), destination.parent, destination.name)
    install_file(temporary_path, destination)
    print(f"  installed {version_of(destination)} at {destination}")


def deno_asset_name(system: str, machine: str) -> str:
    targets = {
        ("linux", "x86_64"): "deno-x86_64-unknown-linux-gnu.zip",
        ("linux", "aarch64"): "deno-aarch64-unknown-linux-gnu.zip",
        ("windows", "x86_64"): "deno-x86_64-pc-windows-msvc.zip",
        ("windows", "aarch64"): "deno-aarch64-pc-windows-msvc.zip",
        ("macos", "x86_64"): "deno-x86_64-apple-darwin.zip",
        ("macos", "aarch64"): "deno-aarch64-apple-darwin.zip",
    }
    try:
        return targets[(system, machine)]
    except KeyError as exc:
        raise UpdaterError(f"No Deno release asset mapping for {system}/{machine}") from exc


def update_deno(destination: Path, dry_run: bool, system: str, machine: str) -> None:
    release_data = release("denoland/deno", "stable")
    archive_name = deno_asset_name(system, machine)
    asset = release_asset(release_data, archive_name)
    tag = release_data.get("tag_name", "unknown")
    print(f"Deno: {version_of(destination) if destination.exists() else 'not installed'} -> {tag}")
    if dry_run:
        return
    archive = download(str(asset["browser_download_url"]), destination.parent, archive_name)
    try:
        member_name = "deno.exe" if system == "windows" else "deno"
        install_zip_member(archive, destination, member_name)
    finally:
        archive.unlink(missing_ok=True)
    print(f"  installed {version_of(destination)} at {destination}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--tool",
        choices=("yt-dlp", "deno"),
        nargs="+",
        default=["yt-dlp", "deno"],
        help="Tools to update (default: yt-dlp deno)",
    )
    parser.add_argument(
        "--channel",
        choices=("stable", "nightly"),
        default="stable",
        help="yt-dlp release channel (Deno always uses its stable release)",
    )
    parser.add_argument(
        "--target",
        choices=SUPPORTED_TARGETS,
        help="Target platform/architecture (defaults to the current machine)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Resolve releases without downloading")
    parser.add_argument(
        "--project-root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Project root (defaults to the directory containing this script's parent)",
    )
    return parser.parse_args()


def main() -> int:
    arguments = parse_args()
    try:
        target, system, machine = platform_target(arguments.target)
        tool_directory = arguments.project_root / "tools" / target
        if not arguments.dry_run:
            tool_directory.mkdir(parents=True, exist_ok=True)
        print(f"Target: {target}")
        print(f"Tools directory: {tool_directory}")
        if "yt-dlp" in arguments.tool:
            update_yt_dlp(
                tool_directory / ("yt-dlp.exe" if system == "windows" else "yt-dlp"),
                arguments.channel,
                arguments.dry_run,
                system,
            )
        if "deno" in arguments.tool:
            update_deno(
                tool_directory / ("deno.exe" if system == "windows" else "deno"),
                arguments.dry_run,
                system,
                machine,
            )
        if arguments.dry_run:
            print("Dry run complete; no files were changed.")
        return 0
    except (UpdaterError, KeyError, TypeError, ValueError) as exc:
        print(f"update_tools: error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
