"""FFmpeg / FFprobe binary discovery (including PyInstaller bundles) and stream inspection."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from .models import InternalStreamInfo, MediaKind
from .subtitle import normalize_lang_code


class MediaProbeError(RuntimeError):
    """Raised when ffprobe fails to inspect a media file."""


def get_base_dir() -> Path:
    """Return the application directory (works both from source and frozen executables)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def find_binary(binary_name: str, search_dir: Path | None = None) -> str:
    """Locate `ffmpeg` or `ffprobe` across bundled PyInstaller dir, app dir, and PATH."""
    exe_name = f"{binary_name}.exe" if os.name == "nt" else binary_name

    # 1. Explicit override directory (if passed)
    if search_dir is not None:
        candidate = search_dir / exe_name
        if candidate.is_file():
            return str(candidate)

    # 2. PyInstaller --onefile extraction directory (sys._MEIPASS)
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(meipass) / exe_name
        if bundled.is_file():
            return str(bundled)

    # 3. Alongside executable / project root
    local_candidate = get_base_dir() / exe_name
    if local_candidate.is_file():
        return str(local_candidate)

    # 4. System PATH
    system_candidate = shutil.which(exe_name) or shutil.which(binary_name)
    if system_candidate:
        return system_candidate

    return binary_name


def check_required_binaries(search_dir: Path | None = None) -> tuple[bool, list[str]]:
    """Verify both `ffmpeg` and `ffprobe` are discoverable on the system."""
    missing: list[str] = []
    for name in ("ffmpeg", "ffprobe"):
        resolved = find_binary(name, search_dir=search_dir)
        if not (Path(resolved).is_file() or shutil.which(resolved)):
            missing.append(name)
    return len(missing) == 0, missing


def get_subprocess_kwargs() -> dict[str, Any]:
    """Return platform-specific subprocess kwargs to suppress Windows console popups."""
    kwargs: dict[str, Any] = {}
    if os.name == "nt":
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        kwargs["startupinfo"] = startupinfo
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    return kwargs


def probe_media_streams(
    video_path: Path,
    ffprobe_bin: str | None = None,
) -> tuple[list[InternalStreamInfo], list[InternalStreamInfo]]:
    """Inspect embedded audio and subtitle streams in `video_path` using ffprobe."""
    binary = ffprobe_bin or find_binary("ffprobe")
    cmd = [
        binary,
        "-v",
        "error",
        "-show_entries",
        "stream=index,codec_type,codec_name:stream_tags=language,title",
        "-of",
        "json",
        str(video_path),
    ]

    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            **get_subprocess_kwargs(),
        )
    except FileNotFoundError as exc:
        raise MediaProbeError(f"ffprobe binary not found ('{binary}').") from exc
    except OSError as exc:
        raise MediaProbeError(f"Failed to execute ffprobe: {exc}") from exc

    if res.returncode != 0:
        detail = res.stderr.strip() or f"exit code {res.returncode}"
        raise MediaProbeError(f"ffprobe failed on '{video_path.name}': {detail}")

    try:
        payload = json.loads(res.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise MediaProbeError(f"Invalid ffprobe JSON for '{video_path.name}': {exc}") from exc

    audios: list[InternalStreamInfo] = []
    subs: list[InternalStreamInfo] = []
    audio_idx = 0
    sub_idx = 0

    for stream in payload.get("streams", []):
        codec_type = stream.get("codec_type")
        if codec_type not in {"audio", "subtitle"}:
            continue

        tags = stream.get("tags") or {}
        lang = normalize_lang_code(tags.get("language"), fallback="und")
        title = str(tags.get("title") or "").strip()
        codec = str(stream.get("codec_name") or "unknown")
        global_idx = int(stream.get("index", 0))

        if codec_type == "audio":
            audios.append(
                InternalStreamInfo(
                    kind=MediaKind.AUDIO,
                    stream_index=audio_idx,
                    global_index=global_idx,
                    codec=codec,
                    language=lang,
                    title=title,
                )
            )
            audio_idx += 1
        else:
            subs.append(
                InternalStreamInfo(
                    kind=MediaKind.SUBTITLE,
                    stream_index=sub_idx,
                    global_index=global_idx,
                    codec=codec,
                    language=lang,
                    title=title,
                )
            )
            sub_idx += 1

    return audios, subs
