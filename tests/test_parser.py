"""Unit tests for series_mux.parser."""

from __future__ import annotations

import unittest
from pathlib import Path

from series_mux.models import MediaKind
from series_mux.parser import (
    classify_media_path,
    compute_name_similarity,
    extract_episode_num,
    extract_season_num,
    format_episode_stem,
    format_movie_stem,
    guess_series_and_season,
    has_strong_episode_marker,
    sanitize_output_stem,
    sanitize_series_name,
)


class TestParser(unittest.TestCase):
    def test_extract_episode_num_standard_multi_ep_and_4digit_patterns(self) -> None:
        cases = {
            "Friends.S06E01.720p.BluRay.x265.mkv": 1,
            "Game.of.Thrones.s08.e06.1080p.WEB-DL.DDP5.1.H.264.mkv": 6,
            "Show.S01E01E02.1080p.WEB-DL.mkv": 1,
            "Show.S01E03-E04.1080p.mkv": 3,
            "Show.S02E05-06.720p.mkv": 5,
            "Breaking_Bad_2x11_HDTV.avi": 11,
            "Gravity.Falls.Ep04.1080p.mp4": 4,
            "Sherlock Episode 03.mkv": 3,
            "07 - The One With The Embryos.mkv": 7,
            "12.srt": 12,
            "[SubsPlease] Frieren - 24 (1080p) [A1B2C3D4].mkv": 24,
            "[SubsPlease] One Piece - 1089 (1080p) [ABCD1234].mkv": 1089,
            "One.Piece.S21E1089.1080p.mkv": 1089,
            "1923.S01E02.1080p.WEB-DL.DDP5.1.H264.mkv": 2,
            "Show.S01E105.720p.mkv": 105,
        }
        for filename, expected in cases.items():
            with self.subTest(filename=filename):
                self.assertEqual(extract_episode_num(filename), expected)

    def test_extract_episode_num_avoids_technical_number_traps_and_movies(self) -> None:
        self.assertIsNone(extract_episode_num("Movie.2024.1920x1080.10bit.x265.DDP5.1.mkv"))
        self.assertIsNone(extract_episode_num("Bonus_Feature_720p_AAC2.0_H.264.mp4"))
        self.assertIsNone(extract_episode_num("Inception.2010.1080p.BluRay.x265.mkv"))
        self.assertIsNone(extract_episode_num("12.Angry.Men.1957.1080p.BluRay.mkv"))
        self.assertIsNone(extract_episode_num("Spider-Man.2.2004.1080p.WEB-DL.mkv"))
        self.assertIsNone(extract_episode_num("300.2006.BluRay.1080p.mkv"))
        self.assertIsNone(extract_episode_num("Dune.Part.2.2024.1080p.WEB-DL.mkv"))
        self.assertEqual(
            extract_episode_num("Friends.S06E14.1920x1080.10bit.x265.AAC2.0.mkv"),
            14,
        )

    def test_has_strong_episode_marker_distinguishes_movies_with_numerals(self) -> None:
        self.assertFalse(has_strong_episode_marker("District.9.1080p.BluRay.mkv"))
        self.assertFalse(has_strong_episode_marker("300.1080p.BluRay.mkv"))
        self.assertFalse(has_strong_episode_marker("Toy.Story.3.720p.BluRay.mkv"))

        self.assertTrue(has_strong_episode_marker("Friends.S06E01.mkv"))
        self.assertTrue(has_strong_episode_marker("07 - The One With The Embryos.mkv"))
        self.assertTrue(has_strong_episode_marker("01.1080p.mkv"))
        self.assertTrue(has_strong_episode_marker("12.srt"))
        self.assertTrue(has_strong_episode_marker(Path("/tv/Season 2/3.mkv")))

    def test_format_movie_stem_editions_and_similarity(self) -> None:
        self.assertEqual(
            format_movie_stem("Inception.2010.1080p.BluRay.x265-RARBG.mkv"),
            "Inception (2010)",
        )
        self.assertEqual(
            format_movie_stem("1917.2019.1080p.WEB-DL.mkv"),
            "1917 (2019)",
        )
        self.assertEqual(
            format_movie_stem("Spider-Man.2.2004.720p.BluRay.mkv"),
            "Spider-Man 2 (2004)",
        )
        self.assertEqual(
            format_movie_stem("Blade.Runner.1982.Final.Cut.1080p.BluRay.mkv"),
            "Blade Runner (1982) - Final Cut",
        )
        self.assertEqual(
            format_movie_stem("Blade.Runner.1982.Directors.Cut.1080p.BluRay.mkv"),
            "Blade Runner (1982) - Director's Cut",
        )
        self.assertEqual(
            format_movie_stem("My_Short_Film_1080p_x264.mp4"),
            "My Short Film",
        )
        self.assertEqual(sanitize_output_stem("Inception: Cut?.mkv"), "Inception Cut")

        sim_match = compute_name_similarity(
            "Inception.2010.fa.srt", "Inception.2010.1080p.BluRay.mkv"
        )
        sim_miss = compute_name_similarity(
            "Inception.2010.fa.srt", "Interstellar.2014.1080p.BluRay.mkv"
        )
        self.assertGreater(sim_match, 0.9)
        self.assertEqual(sim_miss, 0.0)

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
            guess_series_and_season("Show.S01E01E02.1080p.mkv"),
            ("Show", 1),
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
        self.assertEqual(format_episode_stem("One Piece", 21, 1089), "One.Piece.S21E1089")

    def test_classify_media_path(self) -> None:
        self.assertEqual(classify_media_path("ep1.MKV"), MediaKind.VIDEO)
        self.assertEqual(classify_media_path("dub.mka"), MediaKind.AUDIO)
        self.assertEqual(classify_media_path("sub.ass"), MediaKind.SUBTITLE)
        self.assertEqual(classify_media_path("vob.idx"), MediaKind.SUBTITLE)
        self.assertIsNone(classify_media_path("notes.txt"))


if __name__ == "__main__":
    unittest.main()
