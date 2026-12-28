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
    is_binary_subtitle,
    normalize_lang_code,
    resolve_vobsub_index,
)


def _to_cp1256(text: str) -> bytes:
    """Encode Persian text to Windows-1256 (which maps yeh/kaf to U+064A/U+0643)."""
    return text.replace("\u06cc", "\u064a").replace("\u06a9", "\u0643").encode("cp1256")


class TestSubtitle(unittest.TestCase):
    def test_guess_language_from_hint_is_token_safe(self) -> None:
        self.assertEqual(guess_language_from_hint("French"), ("fra", "French"))
        self.assertEqual(guess_language_from_hint("Friends.S01E01.fa.srt"), ("fas", "Persian"))
        self.assertEqual(guess_language_from_hint("English SDH"), ("eng", "English"))
        self.assertEqual(guess_language_from_hint("Persian Dub"), ("fas", "Persian Dub"))
        self.assertEqual(
            guess_language_from_hint("Unknown Track", fallback="und"), ("und", None)
        )

    def test_normalize_lang_code(self) -> None:
        self.assertEqual(normalize_lang_code("per"), "fas")
        self.assertEqual(normalize_lang_code("en"), "eng")
        self.assertEqual(normalize_lang_code("FA"), "fas")
        self.assertEqual(normalize_lang_code("", fallback="und"), "und")

    def test_decode_utf8_bom_utf16_cp1256_short_persian_and_cp1252(self) -> None:
        persian_srt = (
            "1\n00:00:01,000 --> 00:00:03,000\nسلام دوستان، این یک زیرنویس فارسی است.\n"
        )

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

        short_fa = "1\n00:00:01,000 --> 00:00:02,000\nسلام!\n"
        text_short, enc_short = decode_subtitle_bytes(_to_cp1256(short_fa))
        self.assertEqual(enc_short, "cp1256")
        self.assertIn("سلام", text_short)

        french_srt = (
            "1\n00:00:01,000 --> 00:00:03,000\nBonjour, café et crème brûlée à Paris.\n"
        )
        text_1252, enc_1252 = decode_subtitle_bytes(french_srt.encode("cp1252"))
        self.assertEqual(enc_1252, "cp1252")
        self.assertIn("café et crème brûlée", text_1252)

    def test_large_utf8_subtitle_slice_at_64kb_boundary_never_misdetects_as_persian(
        self,
    ) -> None:
        cases = [
            (
                "russian.srt",
                "Привет друзья, это длинные русские субтитры для нашего фильма.",
                ("rus", "Russian"),
            ),
            (
                "japanese.srt",
                "こんにちは皆さん、これは映画のための長い日本語の字幕ファイルです。",
                ("jpn", "Japanese"),
            ),
            (
                "movie.ar.srt",
                "مرحبا يا أصدقاء هذا ملف ترجمة عربي طويل جدا للفيلم السينمائي.",
                ("ara", "Arabic"),
            ),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            for fname, phrase, expected in cases:
                cue = f"1\n00:00:01,000 --> 00:00:03,000\n{phrase}\n\n"
                raw_base = (cue * 1100).encode("utf-8")
                # Force the 65536-byte boundary to cut inside a multi-byte UTF-8 sequence
                split_payload = raw_base
                for pad in range(150):
                    candidate = (b" " * pad) + raw_base
                    try:
                        candidate[:65536].decode("utf-8")
                    except UnicodeDecodeError:
                        split_payload = candidate
                        break

                fpath = tmp_dir / fname
                fpath.write_bytes(split_payload)
                self.assertEqual(detect_subtitle_language(fpath), expected)

    def test_detect_subtitle_language_from_content_and_ass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)

            fa_path = tmp_dir / "ep01.srt"
            fa_path.write_bytes(
                _to_cp1256(
                    "1\n00:00:01,000 --> 00:00:03,000\n"
                    "امروز هوا چقدر خوب است و قرار است فیلم ببینیم.\n"
                )
            )
            self.assertEqual(detect_subtitle_language(fa_path), ("fas", "Persian"))

            ass_path = tmp_dir / "ep01.ass"
            ass_content = (
                "[Script Info]\nTitle: Default ASS\nScriptType: v4.00+\n\n"
                "[V4+ Styles]\nStyle: Default,Arial,20,&H00FFFFFF\n\n"
                "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, "
                "MarginV, Effect, Text\n"
                "Dialogue: 0,0:00:01.00,0:00:04.00,Default,,0,0,0,,"
                "{\\i1}سلام به همه دوستان عزیز{\\i0}\n"
            )
            ass_path.write_text(ass_content, encoding="utf-8")
            self.assertEqual(detect_subtitle_language(ass_path), ("fas", "Persian"))

            en_path = tmp_dir / "track01.srt"
            en_path.write_text(
                "1\n00:00:01,000 --> 00:00:03,000\nHello everyone, welcome to the show!\n",
                encoding="utf-8",
            )
            self.assertEqual(detect_subtitle_language(en_path), ("eng", "English"))

    def test_convert_subtitle_to_utf8_normalizes_persian_yeh_kaf_but_preserves_arabic(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            src = tmp_dir / "raw_fa.srt"
            dst = tmp_dir / "clean_fa.srt"
            src.write_bytes(
                _to_cp1256("1\r\n00:00:01,000 --> 00:00:02,000\r\nتست زیرنویس کودک\r\n")
            )

            ok, enc = convert_subtitle_to_utf8(src, dst)
            self.assertTrue(ok)
            self.assertEqual(enc, "cp1256")
            self.assertEqual(
                dst.read_text(encoding="utf-8"),
                "1\n00:00:01,000 --> 00:00:02,000\nتست زیرنویس کودک\n",
            )

            ar_src = tmp_dir / "movie.ar.srt"
            ar_dst = tmp_dir / "clean_ar.srt"
            ar_src.write_text(
                "1\n00:00:01,000 --> 00:00:02,000\nهذا كتاب عربي جميل في المدينة\n",
                encoding="utf-8",
            )
            ok_ar, _ = convert_subtitle_to_utf8(ar_src, ar_dst)
            self.assertTrue(ok_ar)
            self.assertIn("كتاب عربي", ar_dst.read_text(encoding="utf-8"))

    def test_binary_vobsub_detection_and_idx_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            sub_bin = tmp_dir / "Movie.sub"
            idx_file = tmp_dir / "Movie.idx"
            sub_bin.write_bytes(b"\x00\x00\x01\xba\x44\x00\x04\x00\x04\x01" + b"\x00" * 64)
            idx_file.write_text(
                "# VobSub index file, v7\nid: fa, index: 0\ntimestamp: 00:00:01:000\n",
                encoding="utf-8",
            )

            self.assertTrue(is_binary_subtitle(sub_bin))
            self.assertEqual(resolve_vobsub_index(sub_bin), idx_file)
            self.assertEqual(resolve_vobsub_index(idx_file), idx_file)
            self.assertEqual(detect_subtitle_language(sub_bin), ("fas", "Persian"))
            self.assertEqual(detect_subtitle_language(idx_file), ("fas", "Persian"))

            ok, err = convert_subtitle_to_utf8(sub_bin, tmp_dir / "out.sub")
            self.assertFalse(ok)
            self.assertIn("Binary", err)


if __name__ == "__main__":
    unittest.main()
