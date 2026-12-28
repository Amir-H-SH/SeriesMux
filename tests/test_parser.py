"""Unit tests for series_mux.parser."""

from __future__ import annotations

import unittest
from pathlib import Path

from series_mux.models import MediaKind
from series_mux.parser import (
    classify_media_path,
    extract_episode_num,
    extract_season_num,
    format_episode_stem,
    guess_series_and_season,
    sanitize_series_name,
)


class TestParser(unittest.TestCase):
    def test_extract_episode_num_standard_patterns(self) -> None:
        cases = {
            "Friends.S06E01.720p.BluRay.x265.mkv": 1,
            "Game.of.Thrones.s08.e06.1080p.WEB-DL.DDP5.1.H.264.mkv": 6,
            "Breaking_Bad_2x11_HDTV.avi": 11,
            "Gravity.Falls.Ep04.1080p.mp4": 4,
            "Sherlock Episode 03.mkv": 3,
            "07 - The One With The Embryos.mkv": 7,
            "12.srt": 12,
            "[SubsPlease] Frieren - 24 (1080p) [A1B2C3D4].mkv": 24,
            "1923.S01E02.1080p.WEB-DL.DDP5.1.H264.mkv": 2,
            "Show.S01E105.720p.mkv": 105,
        }
        for filename, expected in cases.items():
            with self.subTest(filename=filename):
                self.assertEqual(extract_episode_num(filename), expected)

    def test_extract_episode_num_avoids_technical_number_traps(self) -> None:
        self.assertIsNone(extract_episode_num("Movie.2024.1920x1080.10bit.x265.DDP5.1.mkv"))
        self.assertIsNone(extract_episode_num("Bonus_Feature_720p_AAC2.0_H.264.mp4"))
        self.assertEqual(
            extract_episode_num("Friends.S06E14.1920x1080.10bit.x265.AAC2.0.mkv"),
            14,
        )

    def test_extract_season_from_filename_and_parent_folder(self) -> None:
        self.assertEqual(extract_season_num("Friends.S06E01.mkv"), 6)
        self.assertEqual(extract_season_num("Show.3x09.mkv"), 3)
        self.assertEqual(extract_season_num(Path("/media/Breaking Bad Season 4/02.mkv")), 4)
        self.assertEqual(extract_season_num(Path("/media/Dark S02/Episode 05.mkv")), 2)
        self.assertIsNone(extract_season_num(Path("/media/Random/01.mkv")))

    def test_guess_series_and_season(self) -> None:
        self.assertEqual(
            guess_series_and_season("game.of.thrones.s04e09.1080p.mkv"),
            ("Game.Of.Thrones", 4),
        )
        self.assertEqual(
            guess_series_and_season(Path("/tv/Breaking Bad Season 3/01 - No Mas.mkv")),
            ("Breaking.Bad", 3),
        )
        self.assertEqual(
            guess_series_and_season("[SubGroup] Attack on Titan - 05 [1080p].mkv"),
            ("Attack.On.Titan", 1),
        )

    def test_sanitize_and_format_episode_stem(self) -> None:
        self.assertEqual(sanitize_series_name("Game: Of / Thrones?"), "Game.Of.Thrones")
        self.assertEqual(format_episode_stem("Friends", 6, 1), "Friends.S06E01")
        self.assertEqual(format_episode_stem("One Piece", 1, 105), "One.Piece.S01E105")

    def test_classify_media_path(self) -> None:
        self.assertEqual(classify_media_path("ep1.MKV"), MediaKind.VIDEO)
        self.assertEqual(classify_media_path("dub.mka"), MediaKind.AUDIO)
        self.assertEqual(classify_media_path("sub.ass"), MediaKind.SUBTITLE)
        self.assertIsNone(classify_media_path("notes.txt"))


if __name__ == "__main__":
    unittest.main()
