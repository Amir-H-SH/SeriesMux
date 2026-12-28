<div align="center">

# SeriesMux

**English** | [فارسی (Persian)](README.fa.md)

[![Release](https://img.shields.io/github/v/release/Amir-H-SH/SeriesMux?display_name=tag)](https://github.com/Amir-H-SH/SeriesMux/releases/latest)
[![CI & Build](https://img.shields.io/github/actions/workflow/status/Amir-H-SH/SeriesMux/release.yml?label=CI%20%26%20Build)](https://github.com/Amir-H-SH/SeriesMux/actions/workflows/release.yml)
[![Python](https://img.shields.io/badge/Python-3.10%2B-blue)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

Lossless **MKV** muxer and metadata cleaner for **movies and multi-season TV series**—stream-copying video, audio, and MKV font attachments with **zero re-encoding**, stripping download-site spam tags and chapters, auto-matching external subtitles and dubs, fixing legacy **Windows-1256** Persian subtitle encodings (including standard `ک/ی` normalization), and setting clean **VLC** track titles and defaults.

<img src="docs/gui-series.png" alt="SeriesMux Desktop GUI — TV Series Mode (Dark Theme)" width="860" />

</div>

---

## Quick Download (Windows)

No Python or FFmpeg installation required—download **`SeriesMux.exe`** directly from the [**Latest Release**](https://github.com/Amir-H-SH/SeriesMux/releases/latest) page (`ffmpeg.exe` and `ffprobe.exe` are already bundled inside).

> **Tip:** You can also drag and drop a movie file or TV season folder directly onto the `SeriesMux.exe` icon in Windows Explorer to launch the GUI with those files preloaded.
>
> **Windows SmartScreen Notice:** Because this open-source executable is not signed with a commercial certificate, Windows may show a *"Windows protected your PC"* prompt on first launch. Click **More info → Run anyway** (you can verify the binary against `SHA256SUMS.txt` on the release page).

---

## How to Use (Step-by-Step)

### 1. Add Movies or TV Seasons

1. Launch **SeriesMux** and **drag & drop** a movie folder, multiple movies, one or more TV season folders, or individual files anywhere onto the window—or use **`+ Folder`** / **`+ Files`**.
2. SeriesMux automatically detects whether your files are **TV episodes** (`S01E01`, `S01E01E02`, `1x02`, `Ep04`, `One Piece - 1089`) or **standalone movies** (`Inception.2010.1080p.BluRay.mkv`, `12.Angry.Men.1957.mkv`, `District.9.1080p.mkv`) and adapts output filenames cleanly without collisions.
3. Sidecar subtitles (`.srt`, `.ass`, `.ssa`, `.vtt`, `.idx`/`.sub`) and external audio dubs (`.mka`, `.mp3`, `.aac`, `.ac3`, `.flac`, `.opus`, `.dts`) in the same folder or subtitle/dub subfolders (`subs/`, `Subs_Fa/`, `dub/`, `audio/`, `زیرنویس/`, ...) are discovered and language-tagged automatically.

### 2. Organize Tracks & Defaults

The **first checked Audio** and **first checked Subtitle** are automatically marked as **Default** in VLC and other media players, while `Forced`, `SDH`, and `Commentary` qualifiers/dispositions on secondary tracks are preserved.

- **TV Series Mode (2+ Episodes, Single or Multi-Season):** Use the top **`All Episodes (Season Defaults)`** card to drag (`⋮⋮`) or nudge (`▲/▼`) tracks into order, uncheck unwanted ad subtitles or dubs, and edit VLC display titles and ISO 639-2 language codes (`eng`, `fas`, `fra`, ...) across all episodes at once. Expand any individual episode card below to attach a missing file, detach a track, or override a checkbox for that episode only.
- **Movie Mode (Single or Multiple Movies):** Each movie card has **completely independent** track order, titles, language codes, and toggles—reordering subtitles on one movie never affects another. Drop extra `.srt`, `.ass`, or `.mka` files directly onto any movie card to attach them immediately.

<p align="center">
  <img src="docs/gui-movie.png" alt="SeriesMux Desktop GUI — Standalone Movie Mode (Light Theme)" width="840" />
</p>

### 3. Mux Losslessly & Open Your Output

1. Review or change the **Output** folder (defaults to `SeriesMux_Output` next to your source video), and toggle **Clean spam tags** or **Strip chapters** as needed.
2. Click **Start Muxing**—video, audio, and MKV font attachments are copied losslessly at disk speed with real-time progress, spam container tags are stripped, and legacy Persian (`Windows-1256`) or UTF-16 subtitles are converted cleanly to UTF-8.
3. Click **Open Folder** to view your clean `.mkv` files (or click **Log ▸** anytime to inspect detailed activity).

<p align="center">
  <img src="docs/vlc-output.png" alt="Clean audio and subtitle track titles displayed in VLC Media Player" width="760" />
</p>

---

## Key Features

- **100% Lossless Stream & Font Copy:** Copies video, audio, and embedded MKV font attachments (`-map 0:V:0`, `-c:v copy`, `-c:a copy`, `-map 0:t?`) without re-encoding—styled `.ass` anime/movie subtitles keep their embedded fonts intact.
- **Movies & Multi-Season TV Series:** Year-safe filename parser supports multi-episode files (`S01E01E02`), 4-digit episode numbers (`E1089`), multi-season batches (`S01` + `S02` together), movie editions (`Director's Cut`, `Final Cut`), and collision-free output filenames.
- **Non-Blocking Native Desktop UI:** Multi-threaded background `ffprobe` scanning, real-time FFmpeg progress reporting, Light & Dark themes (`PySide6-Essentials` + Windows dark title bar sync), and drag-onto-EXE startup loading.
- **Smart Subtitle Normalization:** Content-aware language detection (safe on large >64 KB UTF-8 files), automatic `Windows-1256` / UTF-16 → UTF-8 conversion with Persian `ک/ی` character normalization, binary VobSub (`.idx`/`.sub`) pass-through, and MP4 `mov_text` → `srt` transcoding.
- **Clean Metadata, Chapters & VLC Dispositions:** Strips download-site spam container tags (and optionally spam chapters), preserves `Forced` / `SDH` / `Commentary` qualifiers, and flags the first enabled audio and subtitle as `Default`.
- **Full Scriptable CLI:** Run `main.py` (or `series-mux`) with flags for headless automation, `--dry-run` match previews, and batch processing.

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
# Or open GUI with a folder/file preloaded:
python3 main.py --gui "./Friends Season 6"
```

### Command-Line Interface (CLI)

```bash
# Preview auto-detected episodes and sidecar matches without running FFmpeg
python3 main.py "./Friends Season 6" --dry-run

# Mux a TV season headless with default settings
python3 main.py --cli "./Friends Season 6"

# Mux with external Persian/English subtitles, strip embedded ad subs, and strip chapters
python3 main.py "./Friends Season 6" --sub ./fa_subs --sub ./en_subs --drop-internal-subs --strip-chapters

# Add an external dub folder with custom series name, season number, and output folder
python3 main.py "./Friends Season 6" --dub ./persian_dubs -n "Friends" -s 6 -o ./Cleaned

# Mux a standalone movie with an external subtitle and custom output title
python3 main.py "./Inception.2010.1080p.mkv" --sub "./Inception.fa.srt" -n "Inception (2010)"

# Keep original container metadata instead of stripping it
python3 main.py "./MovieFolder" --keep-metadata
```

Run `python3 main.py --help` to view all CLI options.

---

## Testing & Building from Source

```bash
# Lint and run the full unit, headless UI, and FFmpeg integration test suite
ruff check .
QT_QPA_PLATFORM=offscreen python3 -W error -m unittest discover -s tests -v

# Build a standalone executable (requires: pip install -r requirements-dev.txt)
# Auto-detects ffprobe.exe beside ffmpeg.exe and writes dist/SHA256SUMS.txt
python3 scripts/build_exe.py --ffmpeg ./ffmpeg.exe
```

---

## License & Third-Party Notices

- **SeriesMux** source code is licensed under the **MIT License** — see [LICENSE](LICENSE) for details.
- Standalone Windows releases bundle unmodified **FFmpeg** and **FFprobe** binaries (verified via SHA-256 during CI build), which are licensed under the **GPLv3 / LGPL** (see `FFMPEG-LICENSE.txt` in release assets and [ffmpeg.org/legal.html](https://ffmpeg.org/legal.html)).
