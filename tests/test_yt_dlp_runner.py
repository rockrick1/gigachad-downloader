from pathlib import Path

from gigachad_downloader.core.models import PlaylistItem, ToolPaths
from gigachad_downloader.services.yt_dlp_runner import YtDlpRunner


def test_deno_enables_youtube_ejs_solver() -> None:
    runner = YtDlpRunner(ToolPaths(yt_dlp="yt-dlp", deno="/tools/deno"))

    assert runner._runtime_args() == [
        "--js-runtimes",
        "deno:/tools/deno",
        "--remote-components",
        "ejs:github",
    ]


def test_without_deno_does_not_enable_remote_components() -> None:
    runner = YtDlpRunner(ToolPaths(yt_dlp="yt-dlp"))

    assert runner._runtime_args() == []


def test_download_adds_silence_filter_only_when_enabled(tmp_path: Path) -> None:
    runner = YtDlpRunner(ToolPaths(yt_dlp="yt-dlp", ffmpeg="/tools/ffmpeg"))
    captured: list[list[str]] = []

    class FakeProcess:
        stdout = iter(())
        returncode = 0

        def wait(self) -> int:
            return self.returncode

    def fake_spawn(args: list[str], *, capture_stderr: bool) -> FakeProcess:
        assert capture_stderr is False
        captured.append(args)
        return FakeProcess()

    runner._spawn = fake_spawn  # type: ignore[method-assign]
    runner.download(
        PlaylistItem("video", "https://example.test/video", "Title", 0),
        tmp_path,
        trim_silence=True,
    )

    assert "--force-overwrites" in captured[0]
    assert "--postprocessor-args" in captured[0]
    filter_args = captured[0][captured[0].index("--postprocessor-args") + 1]
    assert filter_args.startswith("ExtractAudio+ffmpeg:-af silenceremove=")
    assert "start_threshold=-50dB" in filter_args
    assert "start_silence=1" in filter_args
    assert "stop_silence=1" in filter_args
