# Changelog

All notable changes to **SeriesMux** are documented in this file.

## [v1.1.0] - 2026-12-28

### Added
- **Multi-Season TV Series Support:** Load and mux multiple seasons (`S01`, `S02`, ...) in a single batch without episode-number collisions, with automatic per-season sidecar matching and `SxxExx` badges.
- **Real-Time FFmpeg Progress Bar:** Live percentage progress during large movie and episode mux jobs via FFmpeg `-progress pipe:1` and container duration probing.
- **Embedded MKV Font Preservation:** Preserves `.ttf` / `.otf` font attachment streams (`-map 0:t?` + `-map_metadata:s:t 0:s:t`) so styled `.ass` / `.ssa` anime and movie subtitles render identically in VLC.
- **Drag-onto-EXE GUI Preload:** Dropping video files or season folders directly onto `SeriesMux.exe` now opens the desktop GUI with those items preloaded (while `--cli` or any CLI flag runs headless).
- **Non-Blocking Background Media Scanner:** Multi-threaded `ProbeWorker` (`ffprobe`) prevents UI freezes when adding large TV seasons or external-drive folders.
- **Metadata & Chapter Controls:** Added **Clean spam tags** and **Strip chapters** (`--strip-chapters` in CLI) toggles directly in the GUI bottom bar.
- **Expanded Filename Parser & Directory Discovery:** Supports multi-episode files (`S01E01E02`, `S01E01-E02`), 4-digit anime episodes (`E1089`), movie editions (`Director's Cut`, `Final Cut`), nested movie folders, and flexible Persian/English subtitle & dub subfolder names (`Subs_Fa/`, `زیرنویس/`, `دوبله/`, ...).
- **Persian `ک/ی` Subtitle Normalization & Binary VobSub Pass-Through:** Normalizes legacy Arabic `ي`/`ك` codepoints to standard Persian `ی`/`ک` when converting `Windows-1256` Persian subtitles to UTF-8, and passes binary `.idx`/`.sub` VobSub pairs straight to FFmpeg without text corruption.

### Fixed
- **Windows `--windowed` Console & Stdio Crash:** Safely attaches to parent Windows console (`AttachConsole`) and guards `None` `stdout`/`stderr` streams so CLI flags (`--help`, `--dry-run`, `--cli`) work cleanly on standalone `SeriesMux.exe`.
- **FFmpeg Subprocess Pipe Deadlock:** Drains `stdout` and `stderr` concurrently in dedicated background threads within deterministic `Popen` context management.
- **>64 KB UTF-8 Subtitle Language Misdetection:** Uses incremental UTF-8 decoding on 64 KB preview slices so multi-byte characters split at the slice boundary never fall back to `cp1256` Persian.
- **Batch Output Overwrite Protection:** Automatically disambiguates colliding output filenames (`Movie (2010) (2).mkv`) across the batch and against all input source paths.
- **Internal Track Qualifiers & Untagged Audio:** Preserves `Forced`, `SDH`, `Signs & Songs`, and `Commentary` stream titles and dispositions while stripping download-site spam URLs, and stops forcing untagged (`und`) audio streams to `English`.
- **Video Cover-Art Stream Selection:** Uses `0:V:0` instead of `0:v:0` so attached cover-art JPEGs are never selected in place of the video stream, and adds `+genpts` for `.avi` inputs.
- **UI Track Edit Persistence:** Commits inline track title and language edits immediately without requiring `Enter` before collapsing or reordering cards, and restores valid values when cleared empty.
- **CLI `--sub` / `--dub` Handling:** Splits multi-language external folders cleanly by language and deduplicates tracks already discovered as sidecars.

### Security, Packaging & CI
- Verified downloaded Windows FFmpeg archive against official `SHA-256` digest during CI release builds.
- Added `FFMPEG-LICENSE.txt` to release artifacts and Third-Party FFmpeg licensing notice in the Help/About dialog.
- Completed PEP 621 packaging metadata in `pyproject.toml`, enforced `ruff check .` in CI, and expanded automated test coverage to **43 unit, headless PySide6 UI, and FFmpeg integration tests**.

---

## [v1.0.0] - Initial Release

- Lossless MKV muxer and metadata cleaner for standalone movies and TV series (`PySide6-Essentials` Light/Dark GUI + scriptable CLI).
- Automatic `Windows-1256` / `UTF-16` to `UTF-8` subtitle conversion, MP4 `mov_text` to `srt` fallback, and VLC `Default` track disposition assignment.
- Automated Linux/Windows CI test matrix and standalone Windows `SeriesMux.exe` PyInstaller release builder with `SHA256SUMS.txt`.
