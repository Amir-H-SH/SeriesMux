<div align="center">

# SeriesMux

**English** | [فارسی (Persian)](README.fa.md)

[![Release](https://img.shields.io/github/v/release/Amir-H-SH/SeriesMux?display_name=tag)](https://github.com/Amir-H-SH/SeriesMux/releases/latest)
[![CI & Build](https://github.com/Amir-H-SH/SeriesMux/actions/workflows/release.yml/badge.svg)](https://github.com/Amir-H-SH/SeriesMux/actions/workflows/release.yml)
[![Python](https://img.shields.io/badge/Python-3.10%2B-blue)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

Lossless **MKV** muxer and metadata cleaner for **movies and TV series**—stream-copying video and audio with **zero re-encoding**, stripping download-site spam tags, auto-matching external subtitles and dubs, fixing legacy **Windows-1256** Persian subtitle encodings, and setting clean **VLC** track titles and defaults.

<img src="docs/gui-series.png" alt="SeriesMux Desktop GUI — TV Series Mode (Dark Theme)" width="860" />

</div>

---

## Quick Download (Windows)

No Python or FFmpeg installation required—download **`SeriesMux.exe`** directly from the [**Latest Release**](https://github.com/Amir-H-SH/SeriesMux/releases/latest) page (`ffmpeg.exe` and `ffprobe.exe` are already bundled inside).

> **Windows SmartScreen Notice:** Because this open-source executable is not signed with a commercial certificate, Windows may show a *"Windows protected your PC"* prompt on first launch. Click **More info → Run anyway** (you can also verify the binary against `SHA256SUMS.txt` on the release page).

---

## How to Use (Step-by-Step)

### 1. Add Movies or a TV Season

1. Launch **SeriesMux** and **drag & drop** a movie folder, multiple movies, a full TV season folder, or individual files anywhere onto the window—or use **`+ Folder`** / **`+ Files`**.
2. SeriesMux automatically detects whether your files are **TV episodes** (`S01E01`, `1x02`, `Ep04`) or **standalone movies** (`Inception.2010.1080p.BluRay.mkv`, `12.Angry.Men.1957.mkv`) and adapts output filenames cleanly.
3. Sidecar subtitles (`.srt`, `.ass`, `.ssa`, `.vtt`, `.sub`) and external audio dubs (`.mka`, `.mp3`, `.aac`, `.ac3`, `.flac`, `.opus`, `.dts`) in the same folder or common subfolders (`subs/`, `dub/`, `audio/`) are discovered and language-tagged automatically.

### 2. Organize Tracks & Defaults

The **first checked Audio** and **first checked Subtitle** are automatically marked as **Default** in VLC and other media players.

- **TV Series Mode (2+ Episodes):** Use the top **`All Episodes (Season Defaults)`** card to drag (`⋮⋮`) or nudge (`▲/▼`) tracks into order, uncheck unwanted ad subtitles or dubs, and edit VLC display titles and ISO 639-2 language codes (`eng`, `fas`, `fra`, ...) for the whole season at once. Expand any individual episode card below to attach a missing file, detach a track, or override a checkbox for that episode only.
- **Movie Mode (Single or Multiple Movies):** Each movie card has **completely independent** track order, titles, language codes, and toggles—reordering subtitles on one movie never affects another. Drop extra `.srt`, `.ass`, or `.mka` files directly onto any movie card to attach them immediately.

<p align="center">
  <img src="docs/gui-movie.png" alt="SeriesMux Desktop GUI — Standalone Movie Mode (Light Theme)" width="840" />
</p>

### 3. Mux Losslessly & Open Your Output

1. Review or change the **Output** folder (defaults to `SeriesMux_Output` next to your source video).
2. Click **Start Muxing**—video and audio streams are copied losslessly at disk speed with zero quality loss, spam container tags are stripped automatically, and legacy Persian (`Windows-1256`) or UTF-16 subtitles are converted cleanly to UTF-8.
3. Click **Open Folder** to view your clean `.mkv` files (or click **Log ▸** anytime to inspect detailed activity).

<p align="center">
  <img src="docs/vlc-output.png" alt="Clean audio and subtitle track titles displayed in VLC Media Player" width="760" />
</p>

---

## Troubleshooting

| Issue | Solution |
|---|---|
| **Subtitle or dub did not auto-match** | Drag the `.srt` / `.ass` / `.mka` file directly onto the target movie or episode card (or click **`+ Attach Track...`** inside the expanded card). |
| **Garbled Persian subtitle characters** | SeriesMux automatically detects and converts `Windows-1256` (`cp1256`) and UTF-16 subtitles to UTF-8 before muxing—no manual conversion needed. |
| **MP4 subtitle fails in MKV container** | MP4 `mov_text` / `tx3g` subtitles are automatically transcoded to `srt` so MKV muxing succeeds cleanly. |
| **Windows SmartScreen warning** | Click **More info → Run anyway**, or verify the executable hash against `SHA256SUMS.txt`. |
| **FFmpeg / FFprobe not found (Linux / Source)** | Install FFmpeg (`sudo apt install ffmpeg`) or place `ffmpeg` and `ffprobe` next to `main.py`. |

---

## Key Features

- **100% Lossless Stream Copy:** Copies video and audio streams (`-c:v copy`, `-c:a copy`) without re-encoding—muxes a full season in seconds with zero quality degradation.
- **Automatic Movies & TV Series Support:** Year-safe filename parser distinguishes TV episodes from standalone movies (`Inception (2010).mkv`, `Dune Part 2 (2024).mkv`) and prevents false episode-number matches on titles containing years or numerals.
- **Unified Single-Workspace Accordion UI:** Native Light & Dark themes (`PySide6-Essentials`, Windows dark title bar sync, remembered across restarts), collapsible **Season Defaults** master controls for series, and fully independent per-movie track ordering and metadata for movies.
- **Smart Subtitle Normalization:** Content-aware Persian/English language detection, automatic `Windows-1256` / UTF-16 → UTF-8 conversion in isolated temporary directories, styled `.ass` preservation, and MP4 `mov_text` fallback.
- **Clean Metadata & VLC Dispositions:** Strips download-site spam container tags by default, sets clean output titles, writes proper ISO 639-2 language codes + `title`/`handler_name`, and flags the first enabled audio and subtitle as Default.
- **Full Scriptable CLI:** Run `main.py` with arguments for headless automation, `--dry-run` match previews, and batch processing.

---

## Running from Source (Linux / Windows / macOS)

### Prerequisites

- **Python 3.10+**
- **FFmpeg** and **FFprobe** in your system `PATH`
- On Ubuntu/Debian, install FFmpeg first:
  ```bash
  sudo apt update && sudo apt install -y ffmpeg
  ```

### Installation

```bash
git clone https://github.com/Amir-H-SH/SeriesMux.git
cd SeriesMux
python3 -m venv .venv
source .venv/bin/activate        # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### Launch Desktop GUI

```bash
python3 main.py
```

### Command-Line Interface (CLI)

```bash
# Preview auto-detected episodes and sidecar matches without running FFmpeg
python3 main.py "./Friends Season 6" --dry-run

# Mux a TV season with external Persian/English subtitles and strip embedded ad subs
python3 main.py "./Friends Season 6" --sub ./fa_subs --sub ./en_subs --drop-internal-subs

# Add an external dub folder with custom series name, season number, and output folder
python3 main.py "./Friends Season 6" --dub ./persian_dubs -n "Friends" -s 6 -o ./Cleaned

# Mux a standalone movie with an external subtitle and custom output title
python3 main.py "./Inception.2010.1080p.mkv" --sub "./Inception.fa.srt" -n "Inception (2010)"

# Keep original container metadata instead of stripping it
python3 main.py "./MovieFolder" --keep-metadata
```

Run `python3 main.py --help` to view all CLI options.

---

## Architecture

```text
SeriesMux/
├── main.py                        # Unified entry point (GUI when no args, CLI otherwise)
├── series_mux/
│   ├── models.py                  # Shared dataclasses (EpisodeItem, TrackSlot, MuxConfig, ...)
│   ├── parser.py                  # Year-safe episode/movie parser, filename cleaner & similarity matcher
│   ├── subtitle.py                # Multi-encoding decoder (UTF-8/UTF-16/CP1256), language detection & ISO-639-2
│   ├── media.py                   # FFmpeg/FFprobe discovery (including PyInstaller _MEIPASS) & probing
│   ├── project.py                 # Dynamic project state (Series + Movies, independent overrides & preview)
│   ├── muxer.py                   # Pure FFmpeg argv builder & cancellable batch mux runner
│   ├── cli.py                     # Command-line interface
│   └── ui/
│       ├── app.py                 # Main PySide6 desktop window (slim header, unified workspace, collapsible log)
│       ├── widgets.py             # SeasonMasterCard, MediaItemCard, drag-reorder rows & EmptyDropZone
│       ├── theme.py               # Neutral Native Light & Dark themes (QPalette + QSS + Win DWM titlebar)
│       ├── dialogs.py             # Quick Guide & About modal with live FFmpeg status
│       └── worker.py              # QThread background mux worker with clean cancellation
├── .github/workflows/release.yml  # Automated Linux/Windows CI tests & Windows EXE release builds
├── scripts/build_exe.py           # Standalone PyInstaller build script with FFmpeg bundling & SHA256SUMS
└── tests/                         # Unit & real FFmpeg/FFprobe end-to-end integration tests (30 tests)
```

---

## Testing & Building from Source

```bash
# Run the full test suite (warnings treated as errors)
python3 -W error -m unittest discover -s tests -v

# Build a standalone executable (requires: pip install -r requirements-dev.txt)
# Auto-detects ffprobe.exe beside ffmpeg.exe and writes dist/SHA256SUMS.txt
python3 scripts/build_exe.py --ffmpeg ./ffmpeg.exe
```

---

## Roadmap (Next Releases)

- **Per-track subtitle delay / sync offset:** Apply positive or negative millisecond timing shifts (`-itsoffset`) directly per subtitle track.
- **Chapter inspection & cleanup:** Preserve, strip, or clean chapter titles inside MKV containers.
- **Custom output naming templates:** Configurable filename patterns for series episodes (e.g., `{series} - S{season:02d}E{ep:02d}`).
- **Subtitle `forced` & `hearing-impaired` flags:** Optional MKV track disposition checkboxes beyond `Default`.
- **Linux AppImage & macOS CI builds:** Prebuilt standalone releases alongside Windows x64.

---

## License

MIT License — see [LICENSE](LICENSE) for details.
