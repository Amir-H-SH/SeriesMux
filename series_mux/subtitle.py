"""Subtitle encoding detection, UTF-8 conversion, Persian normalization, and language inference."""

from __future__ import annotations

import codecs
import re
from pathlib import Path

LANGUAGE_KEYWORDS: dict[str, tuple[str, str]] = {
    "en": ("eng", "English"),
    "eng": ("eng", "English"),
    "english": ("eng", "English"),
    "fa": ("fas", "Persian"),
    "fas": ("fas", "Persian"),
    "per": ("fas", "Persian"),
    "persian": ("fas", "Persian"),
    "farsi": ("fas", "Persian"),
    "ar": ("ara", "Arabic"),
    "ara": ("ara", "Arabic"),
    "arabic": ("ara", "Arabic"),
    "es": ("spa", "Spanish"),
    "spa": ("spa", "Spanish"),
    "spanish": ("spa", "Spanish"),
    "fr": ("fra", "French"),
    "fre": ("fra", "French"),
    "fra": ("fra", "French"),
    "french": ("fra", "French"),
    "de": ("deu", "German"),
    "ger": ("deu", "German"),
    "deu": ("deu", "German"),
    "german": ("deu", "German"),
    "tr": ("tur", "Turkish"),
    "tur": ("tur", "Turkish"),
    "turkish": ("tur", "Turkish"),
    "it": ("ita", "Italian"),
    "ita": ("ita", "Italian"),
    "italian": ("ita", "Italian"),
    "ru": ("rus", "Russian"),
    "rus": ("rus", "Russian"),
    "russian": ("rus", "Russian"),
    "ja": ("jpn", "Japanese"),
    "jp": ("jpn", "Japanese"),
    "jpn": ("jpn", "Japanese"),
    "japanese": ("jpn", "Japanese"),
    "ko": ("kor", "Korean"),
    "kr": ("kor", "Korean"),
    "kor": ("kor", "Korean"),
    "korean": ("kor", "Korean"),
    "zh": ("zho", "Chinese"),
    "chi": ("zho", "Chinese"),
    "zho": ("zho", "Chinese"),
    "chinese": ("zho", "Chinese"),
}

ISO_TO_LABEL: dict[str, str] = {iso: label for iso, label in LANGUAGE_KEYWORDS.values()}

_DUB_KEYWORDS: frozenset[str] = frozenset({"dub", "dubbed", "farsidub", "persiandub"})

ISO_NORMALIZATION: dict[str, str] = {
    "en": "eng",
    "fa": "fas",
    "per": "fas",
    "ar": "ara",
    "es": "spa",
    "fr": "fra",
    "fre": "fra",
    "de": "deu",
    "ger": "deu",
    "tr": "tur",
    "it": "ita",
    "ru": "rus",
    "ja": "jpn",
    "ko": "kor",
    "zh": "zho",
    "chi": "zho",
}

_VOBSUB_PACK_HEADER = b"\x00\x00\x01\xba"
_PGS_HEADER = b"PG\x00"
_VOBSUB_IDX_LANG_RE = re.compile(r"^\s*id:\s*([a-zA-Z]{2,3})\b", flags=re.MULTILINE)

_TOKEN_SPLIT_RE = re.compile(r"[\s._\-\[\]()/\\]+")
_ARABIC_PERSIAN_RUN_RE = re.compile(r"[\u0621-\u06CC]{2,}")
_PERSIAN_SPECIFIC_RE = re.compile(r"[\u067E\u0686\u0698\u06AF\u06A9\u06CC]")
_ARABIC_PERSIAN_CHAR_RE = re.compile(r"[\u0600-\u06FF]")
_CYRILLIC_CHAR_RE = re.compile(r"[\u0400-\u04FF]")
_JAPANESE_KANA_RE = re.compile(r"[\u3040-\u30FF]")
_KOREAN_HANGUL_RE = re.compile(r"[\uAC00-\uD7AF]")
_LATIN_CHAR_RE = re.compile(r"[A-Za-z\u00C0-\u024F]")
_CP1252_MOJIBAKE_RUN_RE = re.compile(r"[\u00C0-\u00FF]{3,}")
_ASS_TAG_RE = re.compile(r"\{[^}]*\}")
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_TIMECODE_LINE_RE = re.compile(r"^\s*\d{1,2}:\d{2}:\d{2}[.,]\d{2,3}\s*-->.*$")

_SAMPLE_READ_BYTES = 65536


def normalize_lang_code(code: str | None, fallback: str = "und") -> str:
    """Normalize a 2-letter or legacy 3-letter language tag to ISO 639-2/T."""
    if not code:
        return fallback
    cleaned = code.strip().lower()
    if not cleaned:
        return fallback
    return ISO_NORMALIZATION.get(cleaned, cleaned)


def normalize_persian_text(text: str) -> str:
    """Normalize legacy Arabic Kaf/Yeh codepoints (`ك`/`ي`) to standard Persian (`ک`/`ی`)."""
    return text.replace("\u0643", "\u06a9").replace("\u064a", "\u06cc")


def is_binary_subtitle(source: Path | bytes) -> bool:
    """Return True if `source` is a binary bitmap subtitle (such as VobSub `.sub` or PGS)."""
    if isinstance(source, Path):
        if not source.is_file():
            return False
        try:
            with source.open("rb") as fh:
                head = fh.read(4096)
        except OSError:
            return False
    else:
        head = source[:4096]

    if not head:
        return False
    if head.startswith(
        (
            codecs.BOM_UTF8,
            codecs.BOM_UTF16_LE,
            codecs.BOM_UTF16_BE,
            codecs.BOM_UTF32_LE,
            codecs.BOM_UTF32_BE,
        )
    ):
        return False
    if head.startswith((_VOBSUB_PACK_HEADER, _PGS_HEADER)):
        return True
    return b"\x00" in head


def resolve_vobsub_index(path: Path) -> Path | None:
    """Locate the `.idx` VobSub index file for a binary `.sub` or `.idx` input."""
    suffix = path.suffix.lower()
    if suffix == ".idx":
        for ext in (".sub", ".SUB"):
            if path.with_suffix(ext).is_file():
                return path
        return None
    if suffix == ".sub" and is_binary_subtitle(path):
        for ext in (".idx", ".IDX"):
            candidate = path.with_suffix(ext)
            if candidate.is_file():
                return candidate
    return None


def guess_language_from_hint(text: str, fallback: str = "und") -> tuple[str, str | None]:
    """Match whole tokens in a track title, filename, or folder name to `(iso_code, label)`."""
    tokens = [t for t in _TOKEN_SPLIT_RE.split(text.lower()) if t]
    has_dub = any(t in _DUB_KEYWORDS for t in tokens)

    for token in tokens:
        if token in LANGUAGE_KEYWORDS:
            iso, label = LANGUAGE_KEYWORDS[token]
            if has_dub:
                return iso, f"{label} Dub"
            return iso, label

    if has_dub:
        return "fas", "Persian Dub"

    return normalize_lang_code(fallback), None


def decode_subtitle_bytes(raw: bytes, *, is_truncated: bool = False) -> tuple[str, str]:
    """Decode raw subtitle bytes into `(text, encoding_name)`.

    When `is_truncated=True` (e.g. a 64 KB preview slice of a large subtitle file),
    trailing incomplete multi-byte UTF-8/UTF-16/UTF-32 codepoints at the slice boundary
    are safely ignored instead of falsely failing strict UTF-8 validation.
    """
    final = not is_truncated
    if raw.startswith(codecs.BOM_UTF8):
        body = raw[len(codecs.BOM_UTF8) :]
        dec = codecs.getincrementaldecoder("utf-8")(errors="replace")
        return dec.decode(body, final=final), "utf-8-sig"
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        dec = codecs.getincrementaldecoder("utf-16")(errors="replace")
        return dec.decode(raw, final=final), "utf-16"
    if raw.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        dec = codecs.getincrementaldecoder("utf-32")(errors="replace")
        return dec.decode(raw, final=final), "utf-32"

    try:
        dec = codecs.getincrementaldecoder("utf-8")(errors="strict")
        return dec.decode(raw, final=final), "utf-8"
    except UnicodeDecodeError:
        pass

    cp1256_text: str | None = None
    try:
        cp1256_text = raw.decode("cp1256", errors="strict")
    except UnicodeDecodeError:
        cp1256_text = None

    cp1252_text: str | None = None
    try:
        cp1252_text = raw.decode("cp1252", errors="strict")
    except UnicodeDecodeError:
        cp1252_text = None

    if cp1256_text is not None:
        arabic_runs = _ARABIC_PERSIAN_RUN_RE.findall(cp1256_text)
        arabic_run_chars = sum(len(r) for r in arabic_runs)
        persian_hits = len(_PERSIAN_SPECIFIC_RE.findall(cp1256_text))
        mojibake_in_1252 = (
            bool(_CP1252_MOJIBAKE_RUN_RE.search(cp1252_text))
            if cp1252_text is not None
            else False
        )
        if (
            arabic_run_chars >= 10
            or (persian_hits >= 1 and arabic_run_chars >= 3)
            or (arabic_run_chars >= 3 and mojibake_in_1252)
        ):
            return cp1256_text, "cp1256"

    if cp1252_text is not None:
        return cp1252_text, "cp1252"

    if cp1256_text is not None:
        return cp1256_text, "cp1256"

    return raw.decode("latin-1"), "latin-1"


def _extract_dialogue_sample(text: str, ext: str, max_chars: int = 8000) -> str:
    """Strip timing metadata and ASS headers so script detection measures dialogue only."""
    ext_lower = ext.lower()
    lines = text[: max_chars * 3].splitlines()
    dialogue_parts: list[str] = []

    if ext_lower in {".ass", ".ssa"}:
        for line in lines:
            if line.startswith("Dialogue:"):
                parts = line.split(",", 9)
                if len(parts) == 10:
                    cleaned = (
                        _ASS_TAG_RE.sub("", parts[9]).replace("\\N", " ").replace("\\n", " ")
                    )
                    dialogue_parts.append(cleaned)
    else:
        for line in lines:
            stripped = line.strip()
            if not stripped or stripped.isdigit() or stripped.upper() == "WEBVTT":
                continue
            if _TIMECODE_LINE_RE.match(stripped):
                continue
            cleaned = _HTML_TAG_RE.sub("", _ASS_TAG_RE.sub("", stripped))
            dialogue_parts.append(cleaned)

    sample = " ".join(dialogue_parts)
    return sample[:max_chars] if sample else text[:max_chars]


def _detect_vobsub_idx_language(idx_path: Path) -> tuple[str, str] | None:
    try:
        with idx_path.open("rb") as fh:
            raw = fh.read(16384)
        content = raw.decode("latin-1", errors="ignore")
    except OSError:
        return None
    match = _VOBSUB_IDX_LANG_RE.search(content)
    if not match:
        return None
    code = match.group(1).lower()
    if code in LANGUAGE_KEYWORDS:
        return LANGUAGE_KEYWORDS[code]
    iso = normalize_lang_code(code, fallback="und")
    return iso, ISO_TO_LABEL.get(iso, "Subtitle")


def detect_subtitle_language(path: Path, sample_text: str | None = None) -> tuple[str, str]:
    """Detect `(iso_code, display_label)` from subtitle dialogue script and path hints."""
    hint_iso, hint_label = guess_language_from_hint(path.stem, fallback="und")
    if hint_label is None and path.parent and path.parent.name:
        hint_iso, hint_label = guess_language_from_hint(path.parent.name, fallback="und")

    if sample_text is None and path.is_file():
        idx_candidate = resolve_vobsub_index(path)
        if idx_candidate is not None:
            from_idx = _detect_vobsub_idx_language(idx_candidate)
            if from_idx is not None:
                return from_idx
            if hint_label is not None:
                return hint_iso, hint_label.removesuffix(" Dub")
            return "und", "Subtitle"

    text = sample_text
    if text is None and path.is_file():
        try:
            with path.open("rb") as fh:
                raw_plus = fh.read(_SAMPLE_READ_BYTES + 1)
            is_truncated = len(raw_plus) > _SAMPLE_READ_BYTES
            raw = raw_plus[:_SAMPLE_READ_BYTES]
            if is_binary_subtitle(raw):
                if hint_label is not None:
                    return hint_iso, hint_label.removesuffix(" Dub")
                return "und", "Subtitle"
            text, _ = decode_subtitle_bytes(raw, is_truncated=is_truncated)
        except OSError:
            text = ""

    if text and path.suffix.lower() == ".idx":
        match = _VOBSUB_IDX_LANG_RE.search(text)
        if match and match.group(1).lower() in LANGUAGE_KEYWORDS:
            return LANGUAGE_KEYWORDS[match.group(1).lower()]

    if text and path.suffix.lower() != ".idx":
        dialogue = _extract_dialogue_sample(text, path.suffix)
        arabic_persian = len(_ARABIC_PERSIAN_CHAR_RE.findall(dialogue))
        cyrillic = len(_CYRILLIC_CHAR_RE.findall(dialogue))
        kana = len(_JAPANESE_KANA_RE.findall(dialogue))
        hangul = len(_KOREAN_HANGUL_RE.findall(dialogue))
        latin = len(_LATIN_CHAR_RE.findall(dialogue))
        total_letters = arabic_persian + cyrillic + kana + hangul + latin

        if total_letters > 0:
            if arabic_persian / total_letters >= 0.25:
                persian_specific = len(_PERSIAN_SPECIFIC_RE.findall(dialogue))
                if hint_iso == "ara" and persian_specific == 0:
                    return "ara", "Arabic"
                return "fas", "Persian"
            if cyrillic / total_letters >= 0.25:
                return "rus", "Russian"
            if kana / total_letters >= 0.15:
                return "jpn", "Japanese"
            if hangul / total_letters >= 0.20:
                return "kor", "Korean"

    if hint_label is not None:
        label = hint_label.removesuffix(" Dub")
        return hint_iso, label

    if text and path.suffix.lower() != ".idx":
        dialogue = _extract_dialogue_sample(text, path.suffix)
        if len(_LATIN_CHAR_RE.findall(dialogue)) >= 10:
            return "eng", "English"

    return "und", "Subtitle"


def convert_subtitle_to_utf8(
    input_path: Path,
    output_path: Path,
    *,
    normalize_persian: bool = True,
) -> tuple[bool, str]:
    """Convert a text subtitle file to clean UTF-8 while preserving its native format."""
    try:
        raw = input_path.read_bytes()
        if is_binary_subtitle(raw):
            return False, "Binary bitmap subtitle cannot be converted to UTF-8 text."
        text, encoding = decode_subtitle_bytes(raw)
        normalized = text.replace("\r\n", "\n").replace("\r", "\n")
        if normalize_persian:
            detected_iso, _ = detect_subtitle_language(input_path, sample_text=normalized)
            if detected_iso == "fas":
                normalized = normalize_persian_text(normalized)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(normalized, encoding="utf-8", newline="\n")
        return True, encoding
    except OSError as exc:
        return False, str(exc)
