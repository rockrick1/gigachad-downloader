# External tools

These binaries are deliberately kept outside Python package code. Add them per target platform during release builds.

Expected layout:

```text
tools/
  linux-x86_64/
    yt-dlp
    ffmpeg
    ffprobe
    deno
  windows-x86_64/
    yt-dlp.exe
    ffmpeg.exe
    ffprobe.exe
    deno.exe
```

Development also works when the tools are installed on `PATH`. Do not commit cookies or browser profile data here.

## Developer updater

The project includes a developer-only updater for yt-dlp and Deno. Run it from the project root:

```bash
python3 scripts/update_tools.py
```

Useful options:

```bash
python3 scripts/update_tools.py --dry-run
python3 scripts/update_tools.py --tool yt-dlp --channel nightly
python3 scripts/update_tools.py --tool deno
```

The updater downloads official release assets into the platform-specific folder, writes through temporary files, and replaces binaries atomically. It is not part of the end-user application; use it when preparing or maintaining a development/release checkout.
