from pathlib import Path

from gigachad_downloader.services import toolchain


def test_path_tools_take_priority_over_bundled_tools(tmp_path: Path, monkeypatch) -> None:
    bundled_dir = tmp_path / "tools" / "linux-x86_64"
    bundled_dir.mkdir(parents=True)
    (bundled_dir / "yt-dlp").touch()
    monkeypatch.delenv("GIGACHAD_TOOLS_DIR", raising=False)
    monkeypatch.setattr(toolchain.sys, "platform", "linux")
    monkeypatch.setattr(toolchain.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(toolchain.shutil, "which", lambda name: f"/path/{name}")

    paths = toolchain.resolve_toolchain(tmp_path)

    assert paths.yt_dlp == "/path/yt-dlp"
    assert paths.deno == "/path/deno"


def test_explicit_tools_directory_takes_priority_over_path(tmp_path: Path, monkeypatch) -> None:
    configured_dir = tmp_path / "custom-tools"
    configured_dir.mkdir()
    (configured_dir / "yt-dlp").touch()
    monkeypatch.setenv("GIGACHAD_TOOLS_DIR", str(configured_dir))
    monkeypatch.setattr(toolchain.sys, "platform", "linux")
    monkeypatch.setattr(toolchain.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(toolchain.shutil, "which", lambda name: f"/path/{name}")

    paths = toolchain.resolve_toolchain(tmp_path)

    assert paths.yt_dlp == str(configured_dir / "yt-dlp")
