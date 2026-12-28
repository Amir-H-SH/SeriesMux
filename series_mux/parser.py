"""Filename parsing, movie/episode detection, similarity matching, and sanitization utilities."""

from __future__ import annotations

import re
from pathlib import Path

from .models import MediaKind

VIDEO_EXTENSIONS: frozenset[str] = frozenset({".mkv", ".mp4", ".avi", ".mov", ".m4v", ".webm"})
AUDIO_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".mka",
        ".mp3",
        ".aac",
        ".ac3",
        ".eac3",
        ".dts",
        ".flac",
        ".wav",
        ".ogg",
        ".opus",
        ".m4a",
    }
)
SUBTITLE_EXTENSIONS: frozenset[str] = frozenset({".srt", ".ass", ".ssa", ".vtt", ".sub", ".idx"})

# Filename-aware token boundaries (treat '_' as a delimiter, unlike regex \b)
_B_START = r"(?:^|(?<=[\s._\-\[\]()]))"
_B_END = r"(?=$|[\s._\-\[\]()])"

_YEAR_RE = re.compile(_B_START + r"((?:19|20)\d{2})" + _B_END)

_TECH_NOISE_RE = re.compile(
    _B_START
    + r"(?:"
    r"\d{3,4}x\d{3,4}"
    r"|(?:360p|480p|576p|720p|1080p|1440p|2160p|4k|8k)"
    r"|(?:x264|x265|h\.?264|h\.?265|hevc|av1|xvid|divx)"
    r"|(?:10bit|8bit|hdr10\+?|hdr|dv|dovi)"
    r"|(?:ddp?5\.1|ddp?2\.0|ddp?7\.1|dd5\.1|aac2\.0|aac5\.1|5\.1|7\.1|2\.0|6ch|2ch"
    r"|ac3|eac3|dts-?hd|dts|flac|opus)"
    r"|(?:bluray|blu-ray|bdrip|brrip|web-?dl|webrip|hdtv|hdrip|dvdrip|remux|proper|repack"
    r"|softsub|hardsub|dubbed|subbed|yify|yts|rarbg|psa|pahe|galaxyrg|extended|unrated"
    r"|directors?\.?cut|final\.?cut|theatrical\.?cut|imax|remastered)"
    r"|(?:19|20)\d{2}"
    r")"
    + _B_END
    + r"|\[[0-9a-fA-F]{8}\]",
    flags=re.IGNORECASE,
)

_SXXEXX_PATTERN = (
    r"[sS](\d{1,2})[\s._\-]*[eE](\d{1,4})(?:[\s._\-]*(?:[eE]\d{1,4}|-\s*[eE]?\d{1,4}))*"
)
_SXXEXX_RE = re.compile(_B_START + _SXXEXX_PATTERN + _B_END)
_NXNN_RE = re.compile(
    _B_START + r"(\d{1,2})x(\d{1,4})(?:-\d{1,4})*" + _B_END, flags=re.IGNORECASE
)
_EP_EXPLICIT_RE = re.compile(
    _B_START + r"(?:(?:episode|ep\.?)[\s._\-]*(\d{1,4})|[eE](\d{1,4}))" + _B_END,
    flags=re.IGNORECASE,
)
_PART_EXPLICIT_RE = re.compile(
    _B_START + r"part[\s._\-]*(\d{1,3})" + _B_END,
    flags=re.IGNORECASE,
)
_LEADING_NUM_RE = re.compile(r"^\s*(\d{1,4})(?:[\s._\-]|$)")
_STRONG_LEADING_EP_RE = re.compile(r"^\s*(?:0\d{1,3}(?:[\s._\-]|$)|\d{1,4}\s*[-–—])")
_DELIMITED_NUM_RE = re.compile(r"(?:[-–—]\s*|\[\s*)(\d{1,4})(?:\s*\]|[\s._\-–—]|$)")
_STANDALONE_NUM_RE = re.compile(_B_START + r"(\d{1,4})" + _B_END)

_SEASON_ONLY_RE = re.compile(
    _B_START + r"(?:season[\s._\-]*(\d{1,2})|[sS](\d{1,2})(?![eE\d]))" + _B_END,
    flags=re.IGNORECASE,
)

_SERIES_SPLIT_RE = re.compile(
    r"[\s._\-\[\(]*(?:"
    + _B_START
    + r"[sS]\d{1,2}[\s._\-]*[eE]\d{1,4}(?:[\s._\-]*(?:[eE]\d{1,4}|-\s*[eE]?\d{1,4}))*"
    + _B_END
    + r"|"
    + _B_START
    + r"\d{1,2}x\d{1,4}(?:-\d{1,4})*"
    + _B_END
    + r"|"
    + _B_START
    + r"(?:episode|ep\.?|season)[\s._\-]*\d{1,4}"
    + _B_END
    + r"|"
    + _B_START
    + r"[eE]\d{1,4}"
    + _B_END
    + r"|"
    + _B_START
    + r"[sS]\d{1,2}"
    + _B_END
    + r"|\s+[-–—]\s+\d{1,4}"
    + _B_END
    + r"|"
    + _B_START
    + r"(?:360p|480p|576p|720p|1080p|1440p|2160p|4k|8k)"
    + _B_END
    + r"|"
    + _B_START
    + r"(?:19|20)\d{2}"
    + _B_END
    + r"|^\d{1,4}[\s._\-]+"
    + r")",
    flags=re.IGNORECASE,
)

_MOVIE_CUT_RE = re.compile(
    _B_START
    + r"(?:"
    r"\d{3,4}x\d{3,4}"
    r"|(?:360p|480p|576p|720p|1080p|1440p|2160p|4k|8k)"
    r"|(?:x264|x265|h\.?264|h\.?265|hevc|av1|xvid|divx)"
    r"|(?:10bit|8bit|hdr10\+?|hdr|dv|dovi)"
    r"|(?:bluray|blu-ray|bdrip|brrip|web-?dl|webrip|hdtv|hdrip|dvdrip|remux|proper|repack"
    r"|softsub|hardsub|dubbed|subbed|yify|yts|rarbg|psa|pahe|galaxyrg|imax|extended|unrated"
    r"|directors?[\s._\-]*cut|final[\s._\-]*cut|theatrical[\s._\-]*cut)"
    r")"
    + _B_END,
    flags=re.IGNORECASE,
)

_MOVIE_EDITION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(_B_START + r"directors?[\s._\-]*cut" + _B_END, re.IGNORECASE),
        "Director's Cut",
    ),
    (re.compile(_B_START + r"final[\s._\-]*cut" + _B_END, re.IGNORECASE), "Final Cut"),
    (
        re.compile(_B_START + r"theatrical(?:[\s._\-]*cut)?" + _B_END, re.IGNORECASE),
        "Theatrical Cut",
    ),
    (
        re.compile(_B_START + r"extended(?:[\s._\-]*(?:cut|edition))?" + _B_END, re.IGNORECASE),
        "Extended",
    ),
    (
        re.compile(_B_START + r"unrated(?:[\s._\-]*(?:cut|edition))?" + _B_END, re.IGNORECASE),
        "Unrated",
    ),
)

_LANG_NOISE_TOKENS: frozenset[str] = frozenset(
    {
        "fa",
        "fas",
        "per",
        "farsi",
        "persian",
        "en",
        "eng",
        "english",
        "sub",
        "subs",
        "subtitle",
        "subtitles",
        "dub",
        "dubbed",
        "audio",
        "farsidub",
        "persiandub",
        "sdh",
        "hi",
        "cc",
        "forced",
        "ar",
        "ara",
        "fr",
        "fra",
        "de",
        "deu",
        "es",
        "spa",
        "tr",
        "tur",
        "ru",
        "rus",
        "ja",
        "jpn",
        "ko",
        "kor",
    }
)

_ILLEGAL_FILENAME_CHARS_RE = re.compile(r'[<>:"/\\|?*\[\]()\x00-\x1f]+')
_SAFE_STEM_ILLEGAL_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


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


def _is_non_year_episode_int(val: int, max_val: int = 1899) -> bool:
    return 1 <= val <= max_val


def extract_episode_num(filename: str | Path) -> int | None:
    """Extract an episode number from a filename using layered heuristics.

    Avoids misclassifying standalone movies that carry a release year (e.g.
    `12.Angry.Men.1957.1080p.mkv` or `Spider-Man.2.2004.BluRay.mkv`) unless an
    explicit episode marker such as `S01E02`, `S01E01E02`, `1x02`, or `Ep04` is present.
    """
    stem = Path(filename).stem

    match = _SXXEXX_RE.search(stem)
    if match:
        return int(match.group(2))

    match = _NXNN_RE.search(stem)
    if match:
        return int(match.group(2))

    has_release_year = bool(_YEAR_RE.search(stem))
    clean = _TECH_NOISE_RE.sub(" ", stem)

    match = _EP_EXPLICIT_RE.search(clean)
    if match:
        val = int(match.group(1) or match.group(2))
        if 0 <= val <= 9999:
            return val

    if has_release_year:
        # Movie release naming (e.g., "12 Angry Men 1957", "Dune Part 2 2024", "300 2006")
        return None

    match = _PART_EXPLICIT_RE.search(clean)
    if match:
        val = int(match.group(1))
        if 0 <= val <= 999:
            return val

    match = _LEADING_NUM_RE.search(clean)
    if match:
        val = int(match.group(1))
        if _is_non_year_episode_int(val):
            return val

    match = _DELIMITED_NUM_RE.search(clean)
    if match:
        val = int(match.group(1))
        if _is_non_year_episode_int(val):
            return val

    for token in _STANDALONE_NUM_RE.findall(clean):
        val = int(token)
        if _is_non_year_episode_int(val):
            return val

    return None


def has_strong_episode_marker(filepath: str | Path) -> bool:
    """Return True when `filepath` carries an unambiguous episode or season marker.

    Distinguishes real episodes (`S01E02`, `1x02`, `Ep04`, `07 - Title`, `01.mkv`,
    `[Group] Show - 1089`, or files inside `Season 1/`) from standalone movies whose
    title happens to include a numeral without a release year (`District.9.1080p.mkv`,
    `300.1080p.BluRay.mkv`, `Toy.Story.3.720p.mkv`).
    """
    p = Path(filepath)
    stem = p.stem

    if _SXXEXX_RE.search(stem) or _NXNN_RE.search(stem):
        return True

    has_release_year = bool(_YEAR_RE.search(stem))
    clean = _TECH_NOISE_RE.sub(" ", stem)

    if _EP_EXPLICIT_RE.search(clean):
        return True
    if has_release_year:
        return False
    if _PART_EXPLICIT_RE.search(clean):
        return True
    if stem.strip().isdigit() or _STRONG_LEADING_EP_RE.search(stem):
        return True
    if _DELIMITED_NUM_RE.search(clean):
        return True
    return extract_season_num(p) is not None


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


def sanitize_output_stem(raw_name: str, fallback: str = "Output") -> str:
    """Sanitize a user-provided or movie output filename stem (preserving spaces & parens)."""
    text = raw_name.strip()
    if text.lower().endswith(".mkv"):
        text = text[:-4]
    cleaned = _SAFE_STEM_ILLEGAL_RE.sub(" ", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ._-")
    return cleaned or fallback


def format_movie_stem(filepath: str | Path) -> str:
    """Clean a standalone movie/video filename into a tidy stem such as `Inception (2010)`."""
    stem = Path(filepath).stem
    stripped = re.sub(r"^\s*\[[^\]]+\]\s*", "", stem).strip()

    year_matches = list(_YEAR_RE.finditer(stripped))
    year: str | None = None
    title_part = stripped
    after_year = ""

    # Pick a release year that leaves a non-empty movie title before it ("1917.2019.1080p")
    for ym in reversed(year_matches):
        before = stripped[: ym.start()].strip(" ._-[]()")
        if before:
            year = ym.group(1)
            title_part = before
            after_year = stripped[ym.end() :]
            break

    edition: str | None = None
    edition_source = after_year if year else stripped
    for pattern, edition_label in _MOVIE_EDITION_PATTERNS:
        if pattern.search(edition_source):
            edition = edition_label
            break

    cut_match = _MOVIE_CUT_RE.search(title_part)
    if cut_match:
        candidate = title_part[: cut_match.start()].strip(" ._-[]()")
        if candidate:
            title_part = candidate

    # Normalize dot/underscore separators to spaces while keeping hyphens like Spider-Man
    title_part = re.sub(r"[\[\]()]+", " ", title_part)
    title_part = re.sub(r"[._]+", " ", title_part)
    title_part = re.sub(r"\s*-\s*$", "", title_part)
    title_part = re.sub(r"\s+", " ", title_part).strip(" ._-")

    if not title_part:
        title_part = sanitize_output_stem(stem, fallback="Movie")

    base = f"{title_part} ({year})" if year else title_part
    if edition and edition.lower() not in title_part.lower():
        base = f"{base} - {edition}"
    return sanitize_output_stem(base, fallback=title_part or "Movie")


def compute_name_similarity(path_a: str | Path, path_b: str | Path) -> float:
    """Compute a normalized token-overlap similarity in [0.0, 1.0] for movie sidecars."""
    tokens_a = _significant_tokens(Path(path_a).stem)
    tokens_b = _significant_tokens(Path(path_b).stem)
    if not tokens_a or not tokens_b:
        return 0.0

    # Exact stem prefix after stripping trailing lang/tech tokens is a very strong signal
    stem_a = " ".join(tokens_a)
    stem_b = " ".join(tokens_b)
    if stem_a == stem_b:
        return 1.0

    set_a, set_b = set(tokens_a), set(tokens_b)
    overlap = len(set_a & set_b)
    if overlap == 0:
        return 0.0
    union = len(set_a | set_b)
    containment = overlap / min(len(set_a), len(set_b))
    jaccard = overlap / union
    return 0.6 * containment + 0.4 * jaccard


def _significant_tokens(stem: str) -> list[str]:
    clean = _TECH_NOISE_RE.sub(" ", stem)
    raw_tokens = re.findall(r"[a-zA-Z0-9\u0600-\u06FF]+", clean.lower())
    return [t for t in raw_tokens if t not in _LANG_NOISE_TOKENS]


def guess_series_and_season(filepath: str | Path) -> tuple[str, int]:
    """Automatically infer `(series_name, season_num)` from a file path and parent folder."""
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
    candidate = re.sub(r"^\s*\d{1,4}[\s._\-]*$", "", candidate).strip(" ._-[]()")
    return candidate


def format_episode_stem(series_name: str, season_num: int, episode_num: int) -> str:
    """Format a standardized episode filename stem such as `Friends.S06E01`."""
    clean_series = sanitize_series_name(series_name)
    if episode_num >= 1000:
        ep_width = 4
    elif episode_num >= 100:
        ep_width = 3
    else:
        ep_width = 2
    return f"{clean_series}.S{season_num:02d}E{episode_num:0{ep_width}d}"
