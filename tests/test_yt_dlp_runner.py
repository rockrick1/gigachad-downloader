from gigachad_downloader.core.models import ToolPaths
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
