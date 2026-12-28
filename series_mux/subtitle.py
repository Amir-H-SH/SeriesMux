"""Subtitle encoding detection, UTF-8 conversion, and language inference."""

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

_TOKEN_SPLIT_RE = re.compile(r"[\s._\-\[\]()/\\]+")
_ARABIC_PERSIAN_RUN_RE = re.compile(r"[\u0621-\u06CC]{2,}")
_PERSIAN_SPECIFIC_RE = re.compile(r"[\u067E\u0686\u0698\u06AF\u06A9\u06CC]")
_ARABIC_PERSIAN_CHAR_RE = re.compile(r"[\u0600-\u06FF]")
_CYRILLIC_CHAR_RE = re.compile(r"[\u0400-\u04FF]")
_JAPANESE_KANA_RE = re.compile(r"[\u3040-\u30FF]")
_KOREAN_HANGUL_RE = re.compile(r"[\uAC00-\uD7AF]")
_LATIN_CHAR_RE = re.compile(r"[A-Za-z\u00C0-\u024F]")
_ASS_TAG_RE = re.compile(r"\{[^}]*\}")
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_TIMECODE_LINE_RE = re.compile(r"^\s*\d{1,2}:\d{2}:\d{2}[.,]\d{2,3}\s*-->.*$")


def normalize_lang_code(code: str | None, fallback: str = "und") -> str:
    """Normalize a 2-letter or legacy 3-letter language tag to ISO 639-2/T."""
    if not code:
        return fallback
    cleaned = code.strip().lower()
    if not cleaned:
        return fallback
    return ISO_NORMALIZATION.get(cleaned, cleaned)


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


def decode_subtitle_bytes(raw: bytes) -> tuple[str, str]:
    """Decode raw subtitle bytes into `(text, encoding_name)`."""
    if raw.startswith(codecs.BOM_UTF8):
        return raw[len(codecs.BOM_UTF8) :].decode("utf-8", errors="replace"), "utf-8-sig"
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return raw.decode("utf-16", errors="replace"), "utf-16"
    if raw.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        return raw.decode("utf-32", errors="replace"), "utf-32"

    try:
        return raw.decode("utf-8", errors="strict"), "utf-8"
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
        if arabic_run_chars >= 10 or (persian_hits >= 1 and arabic_run_chars >= 6):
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
                    cleaned = _ASS_TAG_RE.sub("", parts[9]).replace("\\N", " ").replace("\\n", " ")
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


def detect_subtitle_language(path: Path, sample_text: str | None = None) -> tuple[str, str]:
    """Detect `(iso_code, display_label)` from subtitle dialogue script and path hints."""
    text = sample_text
    if text is None and path.is_file():
        try:
            raw = path.read_bytes()[:65536]
            text, _ = decode_subtitle_bytes(raw)
        except OSError:
            text = ""

    hint_iso, hint_label = guess_language_from_hint(path.stem, fallback="und")
    if hint_label is None and path.parent and path.parent.name:
        hint_iso, hint_label = guess_language_from_hint(path.parent.name, fallback="und")

    if text:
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

    if text:
        dialogue = _extract_dialogue_sample(text, path.suffix)
        if len(_LATIN_CHAR_RE.findall(dialogue)) >= 10:
            return "eng", "English"

    return "und", "Subtitle"


def convert_subtitle_to_utf8(input_path: Path, output_path: Path) -> tuple[bool, str]:
    """Convert a subtitle file to clean UTF-8 while preserving its native format/extension."""
    try:
        raw = input_path.read_bytes()
        text, encoding = decode_subtitle_bytes(raw)
        normalized = text.replace("\r\n", "\n").replace("\r", "\n")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(normalized, encoding="utf-8", newline="\n")
        return True, encoding
    except OSError as exc:
        return False, str(exc)
