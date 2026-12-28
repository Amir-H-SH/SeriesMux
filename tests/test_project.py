"""Unit tests for series_mux.project."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from series_mux.models import InternalStreamInfo, MatchStatus, MediaKind, TrackOrigin
from series_mux.project import SeriesProject


def _fake_prober(_video_path: Path) -> tuple[list[InternalStreamInfo], list[InternalStreamInfo]]:
    audios = [
        InternalStreamInfo(MediaKind.AUDIO, 0, 1, "aac", "eng", "Original"),
        InternalStreamInfo(MediaKind.AUDIO, 1, 2, "aac", "fas", "Dub"),
    ]
    subs = [
        InternalStreamInfo(MediaKind.SUBTITLE, 0, 3, "subrip", "und", "Ad Sub"),
    ]
    return audios, subs


class TestSeriesProject(unittest.TestCase):
    def test_add_videos_from_multiple_directories_and_auto_sidecars(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dir_a = root / "Friends Season 6"
            dir_b = root / "Extra Episodes"
            dir_a.mkdir()
            dir_b.mkdir()

            vid1 = dir_a / "Friends.S06E01.720p.mkv"
            vid2 = dir_b / "Friends.S06E02.720p.mkv"
            en_sub1 = dir_a / "Friends.S06E01.en.srt"
            fa_sub1 = dir_a / "Friends.S06E01.fa.srt"

            vid1.write_bytes(b"fake")
            vid2.write_bytes(b"fake")
            en_sub1.write_text("1\n00:00:01,000 --> 00:00:02,000\nHello world!\n", encoding="utf-8")
            fa_sub1.write_bytes(
                "1\n00:00:01,000 --> 00:00:02,000\nسلام دنیا، چطوری؟\n"
                .replace("\u06cc", "\u064a")
                .encode("cp1256")
            )

            project = SeriesProject(prober=_fake_prober)
            report = project.add_paths([dir_a, vid2])

            self.assertEqual(sorted(report.added_episodes), [1, 2])
            self.assertEqual(project.series_name, "Friends")
            self.assertEqual(project.season_num, 6)
            self.assertEqual(len(project.audio_slots), 2)
            self.assertEqual(len(project.subtitle_slots), 3)
            ext_sub_langs = {
                s.language for s in project.subtitle_slots if s.origin == TrackOrigin.EXTERNAL
            }
            self.assertEqual(ext_sub_langs, {"eng", "fas"})

    def test_one_by_one_external_subtitles_merge_when_disjoint_and_split_when_overlapping(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            d1 = root / "folder_a"
            d2 = root / "folder_b"
            d3 = root / "alt_translation"
            d1.mkdir()
            d2.mkdir()
            d3.mkdir()

            s1 = d1 / "Show.S01E01.srt"
            s2 = d2 / "Show.S01E02.srt"
            s1_alt = d3 / "Show.S01E01.srt"
            for f in (s1, s2, s1_alt):
                f.write_text("1\n00:00:01,000 --> 00:00:02,000\nسلام به همه\n", encoding="utf-8")

            project = SeriesProject(prober=_fake_prober)
            slot1, _ = project.add_external_track_source([s1], kind=MediaKind.SUBTITLE)
            slot2, _ = project.add_external_track_source([s2], kind=MediaKind.SUBTITLE)
            assert slot1 and slot2
            self.assertEqual(slot1.slot_id, slot2.slot_id)
            self.assertEqual(sorted(slot1.episode_files.keys()), [1, 2])
            self.assertEqual(slot1.source_label, "Multiple Folders")

            slot3, _ = project.add_external_track_source([s1_alt], kind=MediaKind.SUBTITLE)
            assert slot3
            self.assertNotEqual(slot3.slot_id, slot1.slot_id)
            self.assertEqual(len(project.subtitle_slots), 2)

    def test_attach_file_to_specific_episode_fills_missing_slot_and_preserves_on_renumber(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            v1 = root / "Show.S01E01.mkv"
            v2 = root / "Show.S01E02.mkv"
            s1 = root / "Show.S01E01.srt"
            dropped_s2 = root / "weird_name_for_ep2.srt"
            v1.write_bytes(b"v")
            v2.write_bytes(b"v")
            s1.write_text("1\n00:00:01,000 --> 00:00:02,000\nسلام قسمت اول\n", encoding="utf-8")
            dropped_s2.write_text("1\n00:00:01,000 --> 00:00:02,000\nسلام قسمت دوم\n", encoding="utf-8")

            project = SeriesProject(prober=_fake_prober)
            project.add_paths([v1, v2], auto_discover_sidecars=False)
            slot, _ = project.add_external_track_source([s1], kind=MediaKind.SUBTITLE)
            assert slot is not None
            self.assertEqual(slot.language, "fas")

            preview_before = project.get_match_preview()
            ep2_row = next(r for r in preview_before if r.episode_num == 2)
            self.assertTrue(ep2_row.has_missing_tracks)

            attached_slot = project.attach_file_to_episode(2, dropped_s2)
            self.assertEqual(attached_slot.slot_id, slot.slot_id)
            self.assertEqual(slot.episode_files[2], dropped_s2.resolve())

            preview_after = project.get_match_preview()
            ep2_row_after = next(r for r in preview_after if r.episode_num == 2)
            self.assertFalse(ep2_row_after.has_missing_tracks)
            matched_cell = next(c for c in ep2_row_after.subtitle_cells if c.slot_id == slot.slot_id)
            self.assertEqual(matched_cell.status, MatchStatus.MATCHED)

            project.renumber_episode(2, 9)
            self.assertIn(9, project.episodes)
            self.assertEqual(slot.episode_files[9], dropped_s2.resolve())

    def test_reorder_and_duplicate_reporting(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            v1 = root / "Show.S01E01.mkv"
            v1_alt = root / "Show.1x01.mkv"
            v1.write_bytes(b"v")
            v1_alt.write_bytes(b"v")

            project = SeriesProject(prober=_fake_prober)
            r1 = project.add_paths([v1], auto_discover_sidecars=False)
            self.assertEqual(r1.added_episodes, [1])

            r2 = project.add_paths([v1_alt], auto_discover_sidecars=False)
            self.assertEqual(r2.replaced_episodes, [1])
            self.assertTrue(any("replaced" in w for w in r2.warnings))

            first_id = project.audio_slots[0].slot_id
            second_id = project.audio_slots[1].slot_id
            project.reorder_slot(MediaKind.AUDIO, 0, 1)
            self.assertEqual([s.slot_id for s in project.audio_slots], [second_id, first_id])


if __name__ == "__main__":
    unittest.main()
