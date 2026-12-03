# Developer tool bundle

This project keeps external binaries outside the Python package. The application looks for `yt-dlp`, `ffmpeg`, `ffprobe`, and `deno` in the platform-specific `tools/` directory first, then on `PATH`.

The updater currently manages only `yt-dlp` and Deno. It is a developer/release-maintenance tool, not an end-user application feature.

## Update the tools

Run these commands from the project root:

```bash
python3 scripts/update_tools.py
```

The default command updates both tools to their stable releases. Use a dry run first when checking what would change:

```bash
python3 scripts/update_tools.py --dry-run
```

Update only one tool:

```bash
python3 scripts/update_tools.py --tool yt-dlp
python3 scripts/update_tools.py --tool deno
```

Use the yt-dlp nightly channel when YouTube changes have broken the stable release:

```bash
python3 scripts/update_tools.py --tool yt-dlp --channel nightly
```

To download binaries for another platform, specify an explicit target. For example, from Linux you can populate the Windows x86_64 bundle:

```bash
python3 scripts/update_tools.py --target windows-x86_64 --dry-run
python3 scripts/update_tools.py --target windows-x86_64
```

Supported targets are `linux-x86_64`, `linux-aarch64`, `windows-x86_64`, `windows-aarch64`, `macos-x86_64`, and `macos-aarch64`. The target controls both the output directory and the release assets; the updater does not need to run on the target operating system.

The updater downloads official release assets, writes them to temporary files, and atomically replaces the destination binary only after the download completes. On Linux it also restores executable permissions.

## Publish a release

The `Build Linux bundle` and `Build Windows bundle` workflows create tested artifacts but do not publish a release automatically. To publish selected builds, open the `Publish release` workflow and choose `Run workflow`.

Provide:

- `linux_build_run_id`: the numeric ID from the successful Linux build URL.
- `windows_build_run_id`: the numeric ID from the successful Windows build URL.
- `tag`: an existing Git tag, such as `v0.1.0` or `0.1.0`. The tag must already exist because the workflow uses `--verify-tag`.
- `release_name`: optional display title; it defaults to the tag.

The publishing workflow downloads both artifacts from exactly those build runs, verifies their SHA-256 files, and creates a new GitHub Release containing the Linux tarball, Windows ZIP, and both checksums. It does not rebuild the applications.

## Platform layout

The updater chooses the directory from the current operating system and architecture unless `--target` is supplied:

```text
tools/
  linux-x86_64/
    yt-dlp
    deno
  windows-x86_64/
    yt-dlp.exe
    deno.exe
```

The application’s lookup logic is in `src/gigachad_downloader/services/toolchain.py`. By default, it uses a tool found on `PATH` before the bundled copy. Set `GIGACHAD_TOOLS_DIR` to explicitly prefer a custom tool directory when needed.

## Verify installed versions

Linux:

```bash
tools/linux-x86_64/yt-dlp --version
tools/linux-x86_64/deno --version
```

Windows PowerShell:

```powershell
tools\windows-x86_64\yt-dlp.exe --version
tools\windows-x86_64\deno.exe --version
```

Restart the downloader after replacing a binary so the next run resolves the updated toolchain.

## Troubleshooting

### The app still uses an old version

Check both the version on `PATH` and the version in the platform-specific `tools/` directory. The app uses `PATH` first by default; `GIGACHAD_TOOLS_DIR` changes that priority for an explicit override.

### A release asset cannot be found

Run the updater with `--dry-run` and confirm that the current operating system and CPU architecture are supported. The script currently maps Linux, Windows, and macOS x86_64/aarch64 targets.

### Linux reports permission denied

Run the updater again; it restores executable permissions. If a binary was copied manually, run `chmod +x` on it.

### YouTube breaks again

Update yt-dlp first. If the stable release is affected, try the nightly channel. Keep Deno updated alongside yt-dlp because it is used for YouTube JavaScript challenges.

The application enables yt-dlp's `ejs:github` remote component when Deno is available. This allows yt-dlp to download the matching external challenge-solver script from the official `yt-dlp/ejs` release. The first YouTube operation after an update therefore needs network access to GitHub; if that access is blocked, the log may report that only storyboard/image formats are available.

## Security and repository rules

- Do not commit cookie files, browser profiles, or other authentication data.
- Do not place user cookies in `tools/`.
- The `tools/` directory is ignored because binaries are local development/release artifacts.
- Packaged releases should include the tested binaries separately from the source checkout.
