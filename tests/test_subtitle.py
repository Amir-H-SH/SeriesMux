"""Unit tests for series_mux.subtitle."""

from __future__ import annotations

import codecs
import tempfile
import unittest
from pathlib import Path

from series_mux.subtitle import (
    convert_subtitle_to_utf8,
    decode_subtitle_bytes,
    detect_subtitle_language,
    guess_language_from_hint,
    normalize_lang_code,
)


def _to_cp1256(text: str) -> bytes:
    """Encode Persian text to Windows-1256 (which maps yeh to U+064A)."""
    return text.replace("\u06cc", "\u064a").encode("cp1256")


class TestSubtitle(unittest.TestCase):
    def test_guess_language_from_hint_is_token_safe(self) -> None:
        self.assertEqual(guess_language_from_hint("French"), ("fra", "French"))
        self.assertEqual(guess_language_from_hint("Friends.S01E01.fa.srt"), ("fas", "Persian"))
        self.assertEqual(guess_language_from_hint("English SDH"), ("eng", "English"))
        self.assertEqual(guess_language_from_hint("Persian Dub"), ("fas", "Persian Dub"))
        self.assertEqual(guess_language_from_hint("Unknown Track", fallback="und"), ("und", None))

    def test_normalize_lang_code(self) -> None:
        self.assertEqual(normalize_lang_code("per"), "fas")
        self.assertEqual(normalize_lang_code("en"), "eng")
        self.assertEqual(normalize_lang_code("FA"), "fas")
        self.assertEqual(normalize_lang_code("", fallback="und"), "und")

    def test_decode_utf8_bom_utf16_cp1256_and_cp1252(self) -> None:
        persian_srt = "1\n00:00:01,000 --> 00:00:03,000\nسلام دوستان، این یک زیرنویس فارسی است.\n"

        text, enc = decode_subtitle_bytes(persian_srt.encode("utf-8"))
        self.assertEqual(enc, "utf-8")
        self.assertIn("سلام دوستان", text)

        text_bom, enc_bom = decode_subtitle_bytes(codecs.BOM_UTF8 + persian_srt.encode("utf-8"))
        self.assertEqual(enc_bom, "utf-8-sig")
        self.assertTrue(text_bom.startswith("1\n"))

        text_16, enc_16 = decode_subtitle_bytes(persian_srt.encode("utf-16"))
        self.assertEqual(enc_16, "utf-16")
        self.assertIn("زیرنویس فارسی", text_16)

        text_1256, enc_1256 = decode_subtitle_bytes(_to_cp1256(persian_srt))
        self.assertEqual(enc_1256, "cp1256")
        self.assertIn("سلام دوستان", text_1256)

        french_srt = "1\n00:00:01,000 --> 00:00:03,000\nBonjour, café et crème brûlée à Paris.\n"
        text_1252, enc_1252 = decode_subtitle_bytes(french_srt.encode("cp1252"))
        self.assertEqual(enc_1252, "cp1252")
        self.assertIn("café et crème brûlée", text_1252)

    def test_detect_subtitle_language_from_content_and_ass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)

            fa_path = tmp_dir / "ep01.srt"
            fa_path.write_bytes(
                _to_cp1256(
                    "1\n00:00:01,000 --> 00:00:03,000\nامروز هوا چقدر خوب است و قرار است فیلم ببینیم.\n"
                )
            )
            self.assertEqual(detect_subtitle_language(fa_path), ("fas", "Persian"))

            ass_path = tmp_dir / "ep01.ass"
            ass_content = (
                "[Script Info]\nTitle: Default ASS\nScriptType: v4.00+\n\n"
                "[V4+ Styles]\nStyle: Default,Arial,20,&H00FFFFFF\n\n"
                "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
                "Dialogue: 0,0:00:01.00,0:00:04.00,Default,,0,0,0,,{\\i1}سلام به همه دوستان عزیز{\\i0}\n"
            )
            ass_path.write_text(ass_content, encoding="utf-8")
            self.assertEqual(detect_subtitle_language(ass_path), ("fas", "Persian"))

            en_path = tmp_dir / "track01.srt"
            en_path.write_text(
                "1\n00:00:01,000 --> 00:00:03,000\nHello everyone, welcome to the show!\n",
                encoding="utf-8",
            )
            self.assertEqual(detect_subtitle_language(en_path), ("eng", "English"))

    def test_convert_subtitle_to_utf8_preserves_content_and_newlines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            src = tmp_dir / "raw_fa.srt"
            dst = tmp_dir / "clean_fa.srt"
            src.write_bytes(_to_cp1256("1\r\n00:00:01,000 --> 00:00:02,000\r\nتست زیرنویس\r\n"))

            ok, enc = convert_subtitle_to_utf8(src, dst)
            self.assertTrue(ok)
            self.assertEqual(enc, "cp1256")
            self.assertEqual(
                dst.read_text(encoding="utf-8"),
                "1\n00:00:01,000 --> 00:00:02,000\nتست زيرنويس\n",
            )


if __name__ == "__main__":
    unittest.main()
