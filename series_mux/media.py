"""FFmpeg / FFprobe binary discovery (including PyInstaller bundles) and stream inspection."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .models import InternalStreamInfo, MediaKind
from .subtitle import normalize_lang_code

DEFAULT_PROBE_TIMEOUT: float = 30.0


@dataclass(frozen=True)
class MediaProbeInfo:
    """Complete ffprobe result for a single video container."""

    audios: list[InternalStreamInfo]
    subtitles: list[InternalStreamInfo]
    duration_seconds: float = 0.0
    has_attachments: bool = False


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


def probe_media_info(
    video_path: Path,
    ffprobe_bin: str | None = None,
    timeout: float = DEFAULT_PROBE_TIMEOUT,
) -> MediaProbeInfo:
    """Inspect embedded audio/subtitle/attachment streams and duration using ffprobe."""
    binary = ffprobe_bin or find_binary("ffprobe")
    entries = (
        "format=duration:"
        "stream=index,codec_type,codec_name:"
        "stream_disposition=default,forced,hearing_impaired,comment:"
        "stream_tags=language,title"
    )
    cmd = [
        binary,
        "-v",
        "error",
        "-show_entries",
        entries,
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
            timeout=timeout,
            **get_subprocess_kwargs(),
        )
    except subprocess.TimeoutExpired as exc:
        raise MediaProbeError(
            f"ffprobe timed out after {timeout:.0f}s on '{video_path.name}'."
        ) from exc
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

    duration_seconds = 0.0
    raw_duration = (payload.get("format") or {}).get("duration")
    if raw_duration is not None:
        try:
            duration_seconds = max(0.0, float(raw_duration))
        except (TypeError, ValueError):
            duration_seconds = 0.0

    audios: list[InternalStreamInfo] = []
    subs: list[InternalStreamInfo] = []
    has_attachments = False
    audio_idx = 0
    sub_idx = 0

    for stream in payload.get("streams", []):
        codec_type = stream.get("codec_type")
        if codec_type == "attachment":
            has_attachments = True
            continue
        if codec_type not in {"audio", "subtitle"}:
            continue

        tags = stream.get("tags") or {}
        disp = stream.get("disposition") or {}
        lang = normalize_lang_code(tags.get("language"), fallback="und")
        title = str(tags.get("title") or "").strip()
        codec = str(stream.get("codec_name") or "unknown")
        global_idx = int(stream.get("index", 0))
        is_forced = bool(disp.get("forced"))
        is_sdh = bool(disp.get("hearing_impaired"))
        is_comment = bool(disp.get("comment"))

        if codec_type == "audio":
            audios.append(
                InternalStreamInfo(
                    kind=MediaKind.AUDIO,
                    stream_index=audio_idx,
                    global_index=global_idx,
                    codec=codec,
                    language=lang,
                    title=title,
                    forced=is_forced,
                    hearing_impaired=is_sdh,
                    comment=is_comment,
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
                    forced=is_forced,
                    hearing_impaired=is_sdh,
                    comment=is_comment,
                )
            )
            sub_idx += 1

    return MediaProbeInfo(
        audios=audios,
        subtitles=subs,
        duration_seconds=duration_seconds,
        has_attachments=has_attachments,
    )


def probe_media_details(
    video_path: Path,
    ffprobe_bin: str | None = None,
    timeout: float = DEFAULT_PROBE_TIMEOUT,
) -> tuple[list[InternalStreamInfo], list[InternalStreamInfo], float]:
    """Inspect embedded audio/subtitle streams and container duration using ffprobe."""
    info = probe_media_info(video_path, ffprobe_bin=ffprobe_bin, timeout=timeout)
    return info.audios, info.subtitles, info.duration_seconds


def probe_media_streams(
    video_path: Path,
    ffprobe_bin: str | None = None,
    timeout: float = DEFAULT_PROBE_TIMEOUT,
) -> tuple[list[InternalStreamInfo], list[InternalStreamInfo]]:
    """Inspect embedded audio and subtitle streams in `video_path` using ffprobe."""
    audios, subs, _ = probe_media_details(
        video_path, ffprobe_bin=ffprobe_bin, timeout=timeout
    )
    return audios, subs
