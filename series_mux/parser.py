"""Filename parsing, episode/season detection, and sanitization utilities."""

from __future__ import annotations

import re
from pathlib import Path

from .models import MediaKind

VIDEO_EXTENSIONS: frozenset[str] = frozenset({".mkv", ".mp4", ".avi", ".mov", ".m4v", ".webm"})
AUDIO_EXTENSIONS: frozenset[str] = frozenset(
    {".mka", ".mp3", ".aac", ".ac3", ".eac3", ".dts", ".flac", ".wav", ".ogg", ".opus", ".m4a"}
)
SUBTITLE_EXTENSIONS: frozenset[str] = frozenset({".srt", ".ass", ".ssa", ".vtt", ".sub"})

# Filename-aware token boundaries (treat '_' as a delimiter, unlike regex \b)
_B_START = r"(?:^|(?<=[\s._\-\[\]()]))"
_B_END = r"(?=$|[\s._\-\[\]()])"

_TECH_NOISE_RE = re.compile(
    _B_START
    + r"(?:"
    r"\d{3,4}x\d{3,4}"
    r"|(?:360p|480p|576p|720p|1080p|1440p|2160p|4k|8k)"
    r"|(?:x264|x265|h\.?264|h\.?265|hevc|av1|xvid|divx)"
    r"|(?:10bit|8bit|hdr10\+?|hdr|dv|dovi)"
    r"|(?:ddp?5\.1|ddp?2\.0|ddp?7\.1|dd5\.1|aac2\.0|aac5\.1|5\.1|7\.1|2\.0|6ch|2ch|ac3|eac3|dts-?hd|dts|flac|opus)"
    r"|(?:bluray|blu-ray|bdrip|brrip|web-?dl|webrip|hdtv|hdrip|dvdrip|remux|proper|repack|softsub|hardsub|dubbed|subbed)"
    r"|(?:19|20)\d{2}"
    r")"
    + _B_END
    + r"|\[[0-9a-fA-F]{8}\]",
    flags=re.IGNORECASE,
)

_SXXEXX_RE = re.compile(_B_START + r"[sS](\d{1,2})[\s._\-]*[eE](\d{1,3})" + _B_END)
_NXNN_RE = re.compile(_B_START + r"(\d{1,2})x(\d{1,3})" + _B_END, flags=re.IGNORECASE)
_EP_EXPLICIT_RE = re.compile(
    _B_START + r"(?:(?:episode|ep\.?|part)[\s._\-]*(\d{1,3})|[eE](\d{1,3}))" + _B_END,
    flags=re.IGNORECASE,
)
_LEADING_NUM_RE = re.compile(r"^\s*(\d{1,3})(?:[\s._\-]|$)")
_DELIMITED_NUM_RE = re.compile(r"(?:[-–—]\s*|\[\s*)(\d{1,3})(?:\s*\]|[\s._\-–—]|$)")
_STANDALONE_NUM_RE = re.compile(_B_START + r"(\d{1,3})" + _B_END)

_SEASON_ONLY_RE = re.compile(
    _B_START + r"(?:season[\s._\-]*(\d{1,2})|[sS](\d{1,2})(?![eE\d]))" + _B_END,
    flags=re.IGNORECASE,
)

_SERIES_SPLIT_RE = re.compile(
    r"[\s._\-\[\(]*(?:"
    + _B_START
    + r"[sS]\d{1,2}[\s._\-]*[eE]\d{1,3}"
    + _B_END
    + r"|"
    + _B_START
    + r"\d{1,2}x\d{1,3}"
    + _B_END
    + r"|"
    + _B_START
    + r"(?:episode|ep\.?|season)[\s._\-]*\d{1,3}"
    + _B_END
    + r"|"
    + _B_START
    + r"[eE]\d{1,3}"
    + _B_END
    + r"|"
    + _B_START
    + r"[sS]\d{1,2}"
    + _B_END
    + r"|\s+[-–—]\s+\d{1,3}"
    + _B_END
    + r"|"
    + _B_START
    + r"(?:360p|480p|576p|720p|1080p|1440p|2160p|4k|8k)"
    + _B_END
    + r"|"
    + _B_START
    + r"(?:19|20)\d{2}"
    + _B_END
    + r"|^\d{1,3}[\s._\-]+"
    + r")",
    flags=re.IGNORECASE,
)

_ILLEGAL_FILENAME_CHARS_RE = re.compile(r'[<>:"/\\|?*\[\]()\x00-\x1f]+')


def classify_media_path(path: str | Path) -> MediaKind | None:
    """Return the MediaKind for a file path based on extension, or None if unsupported."""
    ext = Path(path).suffix.lower()
    if ext in VIDEO_EXTENSIONS:
        return MediaKind.VIDEO
    if ext in AUDIO_EXTENSIONS:
        return MediaKind.AUDIO
    if ext in SUBTITLE_EXTENSIONS:
        return MediaKind.SUBTITLE
    return None


def extract_episode_num(filename: str | Path) -> int | None:
    """Extract an episode number from a filename using layered heuristics."""
    stem = Path(filename).stem

    match = _SXXEXX_RE.search(stem)
    if match:
        return int(match.group(2))

    match = _NXNN_RE.search(stem)
    if match:
        return int(match.group(2))

    clean = _TECH_NOISE_RE.sub(" ", stem)

    match = _EP_EXPLICIT_RE.search(clean)
    if match:
        val = int(match.group(1) or match.group(2))
        if 0 <= val <= 999:
            return val

    match = _LEADING_NUM_RE.search(clean)
    if match:
        val = int(match.group(1))
        if 1 <= val <= 999:
            return val

    match = _DELIMITED_NUM_RE.search(clean)
    if match:
        val = int(match.group(1))
        if 1 <= val <= 999:
            return val

    for token in _STANDALONE_NUM_RE.findall(clean):
        val = int(token)
        if 1 <= val <= 999:
            return val

    return None


def extract_season_num(path: str | Path) -> int | None:
    """Extract a season number from the filename stem, falling back to its parent folder."""
    p = Path(path)
    candidates = [p.stem]
    if p.parent and p.parent.name:
        candidates.append(p.parent.name)

    for text in candidates:
        match = _SXXEXX_RE.search(text)
        if match:
            return int(match.group(1))

        match = _NXNN_RE.search(text)
        if match:
            return int(match.group(1))

        match = _SEASON_ONLY_RE.search(text)
        if match:
            return int(match.group(1) or match.group(2))

    return None


def sanitize_series_name(raw_name: str) -> str:
    """Sanitize a series title into a clean, cross-platform dot-separated stem."""
    cleaned = _ILLEGAL_FILENAME_CHARS_RE.sub(" ", raw_name.strip())
    words = [w for w in re.split(r"[\s._\-]+", cleaned) if w]
    if not words:
        return "Series"
    formatted = [w if w.isupper() and len(w) <= 4 else w.capitalize() for w in words]
    return ".".join(formatted)


def guess_series_and_season(filepath: str | Path) -> tuple[str, int]:
    """Automatically infer `(series_name, season_num)` from a file path and its parent folder."""
    p = Path(filepath)
    season = extract_season_num(p)
    season_num = season if season is not None else 1

    series_candidate = _extract_series_fragment(p.stem)
    if not series_candidate and p.parent and p.parent.name:
        parent_name = p.parent.name
        if parent_name.lower() not in {"videos", "video", "episodes", "downloads", "season"}:
            series_candidate = _extract_series_fragment(parent_name)

    series_name = sanitize_series_name(series_candidate) if series_candidate else "Series"
    return series_name, season_num


def _extract_series_fragment(text: str) -> str:
    """Return the leading series title portion before episode/season/tech markers."""
    stripped = re.sub(r"^\s*\[[^\]]+\]\s*", "", text)
    parts = _SERIES_SPLIT_RE.split(stripped, maxsplit=1)
    candidate = parts[0] if parts else ""
    candidate = re.sub(r"^\s*\d{1,3}[\s._\-]*$", "", candidate).strip(" ._-[]()")
    return candidate


def format_episode_stem(series_name: str, season_num: int, episode_num: int) -> str:
    """Format a standardized episode filename stem such as `Friends.S06E01`."""
    clean_series = sanitize_series_name(series_name)
    ep_width = 3 if episode_num >= 100 else 2
    return f"{clean_series}.S{season_num:02d}E{episode_num:0{ep_width}d}"
