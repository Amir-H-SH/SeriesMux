"""Unit and real FFmpeg/FFprobe end-to-end integration tests for series_mux.muxer."""

from __future__ import annotations

import json
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

from series_mux.media import check_required_binaries, find_binary, probe_media_info
from series_mux.models import (
    EpisodeItem,
    InternalStreamInfo,
    MediaKind,
    ProjectMode,
    TrackOrigin,
    TrackSlot,
)
from series_mux.muxer import BatchMuxRunner, build_ffmpeg_command
from series_mux.project import SeriesProject

HAS_FFMPEG, _ = check_required_binaries()


class TestBuildFFmpegCommand(unittest.TestCase):
    def test_command_builder_order_dispositions_chapters_and_attachments(self) -> None:
        ep = EpisodeItem(
            episode_num=1,
            video_path=Path("/tmp/in.mp4"),
            internal_audios=[InternalStreamInfo(MediaKind.AUDIO, 0, 1, "aac", "eng", "")],
            internal_subs=[
                InternalStreamInfo(MediaKind.SUBTITLE, 0, 2, "mov_text", "eng", ""),
                InternalStreamInfo(
                    MediaKind.SUBTITLE, 1, 3, "subrip", "eng", "Forced", forced=True
                ),
            ],
            probed=True,
            has_attachments=True,
        )
        audio_slots = [
            TrackSlot(
                "int_a_0", MediaKind.AUDIO, TrackOrigin.INTERNAL, "English", "eng", True, 0
            ),
            TrackSlot(
                "disabled_a", MediaKind.AUDIO, TrackOrigin.EXTERNAL, "Skip", "fas", False
            ),
        ]
        sub_slots = [
            TrackSlot(
                "int_s_0", MediaKind.SUBTITLE, TrackOrigin.INTERNAL, "English", "eng", True, 0
            ),
            TrackSlot(
                "int_s_1",
                MediaKind.SUBTITLE,
                TrackOrigin.INTERNAL,
                "English (Forced)",
                "eng",
                True,
                1,
            ),
        ]

        cmd = build_ffmpeg_command(
            ffmpeg_bin="ffmpeg",
            episode=ep,
            output_path=Path("/tmp/Show.S01E01.mkv"),
            episode_title="Show.S01E01",
            audio_slots=audio_slots,
            subtitle_slots=sub_slots,
            prepared_external_subs={},
            strip_global_metadata=True,
            strip_chapters=True,
        )

        self.assertIn("-map_metadata", cmd)
        self.assertIn("-map_metadata:s:t", cmd)
        self.assertIn("-map_chapters", cmd)
        self.assertIn("0:V:0", cmd)
        self.assertIn("0:t?", cmd)
        self.assertIn("-c:v", cmd)
        c_s_idx = cmd.index("-c:s:0")
        self.assertEqual(cmd[c_s_idx + 1], "srt")
        self.assertIn("-disposition:a:0", cmd)
        self.assertIn("-disposition:s:0", cmd)
        d_s1_idx = cmd.index("-disposition:s:1")
        self.assertEqual(cmd[d_s1_idx + 1], "forced")


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg and ffprobe are required for integration tests")
class TestMuxerEndToEnd(unittest.TestCase):
    def _run_ffmpeg(self, args: list[str]) -> None:
        ffmpeg_bin = find_binary("ffmpeg")
        res = subprocess.run(
            [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", *args],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, msg=f"ffmpeg setup failed: {res.stderr}")

    def _probe_full_json(self, path: Path) -> dict:
        ffprobe_bin = find_binary("ffprobe")
        entries = (
            "chapters:format_tags:"
            "stream=index,codec_type,codec_name:"
            "stream_disposition=default,forced:"
            "stream_tags=language,title,filename"
        )
        res = subprocess.run(
            [
                ffprobe_bin,
                "-v",
                "error",
                "-show_entries",
                entries,
                "-of",
                "json",
                str(path),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        return json.loads(res.stdout)

    def test_full_pipeline_mkv_with_cp1256_srt_ass_fonts_and_external_dub(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src_dir = root / "Test Show Season 2"
            src_dir.mkdir()
            out_dir = root / "Output"

            ad_srt = root / "ad.srt"
            ad_srt.write_text(
                "1\n00:00:00,100 --> 00:00:00,900\nDOWNLOADED FROM SPAM SITE\n",
                encoding="utf-8",
            )
            dummy_font = root / "CustomFont.ttf"
            dummy_font.write_bytes(b"\x00\x01\x00\x00" + b"FAKE_TTF_DATA" * 8)

            vid_path = src_dir / "Test.Show.S02E01.720p.mkv"
            self._run_ffmpeg(
                [
                    "-f",
                    "lavfi",
                    "-i",
                    "color=c=black:s=160x90:d=1",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=frequency=440:duration=1",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=frequency=660:duration=1",
                    "-i",
                    str(ad_srt),
                    "-map",
                    "0:v:0",
                    "-map",
                    "1:a:0",
                    "-map",
                    "2:a:0",
                    "-map",
                    "3:s:0",
                    "-attach",
                    str(dummy_font),
                    "-metadata:s:t:0",
                    "mimetype=application/x-truetype-font",
                    "-metadata",
                    "title=JUNK_TITLE",
                    "-metadata",
                    "comment=SPAM_WEBSITE",
                    "-metadata:s:a:0",
                    "language=eng",
                    "-metadata:s:a:1",
                    "language=per",
                    "-metadata:s:s:0",
                    "language=und",
                    "-c:v",
                    "libx264",
                    "-t",
                    "1",
                    "-c:a",
                    "aac",
                    "-c:s",
                    "srt",
                    str(vid_path),
                ]
            )

            fa_srt = root / "fa_subs" / "ep01.srt"
            fa_srt.parent.mkdir()
            fa_srt.write_bytes(
                "1\n00:00:00,100 --> 00:00:00,900\nسلام دوستان عزیز، این تست نهایی است.\n"
                .replace("\u06cc", "\u064a")
                .encode("cp1256")
            )

            en_ass = root / "en_subs" / "Test.Show.S02E01.ass"
            en_ass.parent.mkdir()
            en_ass.write_text(
                "[Script Info]\nTitle: EN\nScriptType: v4.00+\n\n"
                "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, "
                "SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, "
                "StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
                "Alignment, MarginL, MarginR, MarginV, Encoding\n"
                "Style: Default,Arial,20,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,"
                "0,0,0,0,100,100,0,0,1,2,2,2,10,10,10,1\n\n"
                "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, "
                "MarginV, Effect, Text\n"
                "Dialogue: 0,0:00:00.10,0:00:00.90,Default,,0,0,0,,Hello from styled ASS!\n",
                encoding="utf-8",
            )

            ext_dub = root / "dub" / "ep01_dub.mka"
            ext_dub.parent.mkdir()
            self._run_ffmpeg(
                [
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=frequency=880:duration=1",
                    "-c:a",
                    "aac",
                    str(ext_dub),
                ]
            )

            project = SeriesProject(prober=probe_media_info)
            project.add_paths([vid_path], auto_discover_sidecars=False)
            self.assertEqual(project.series_name, "Test.Show")
            self.assertEqual(project.season_num, 2)

            project.audio_slots[1].enabled = False
            project.subtitle_slots[0].enabled = False

            dub_slot, _ = project.add_external_track_source(
                [ext_dub],
                kind=MediaKind.AUDIO,
                title="Studio Dub",
                language="fas",
            )
            fa_slot, _ = project.add_external_track_source([fa_srt], kind=MediaKind.SUBTITLE)
            en_slot, _ = project.add_external_track_source([en_ass], kind=MediaKind.SUBTITLE)
            assert dub_slot and fa_slot and en_slot

            project.subtitle_slots = [fa_slot, en_slot, project.subtitle_slots[0]]

            config = project.build_mux_config(output_dir=out_dir)
            runner = BatchMuxRunner()
            progress_events: list[tuple[int, int, int]] = []
            percent_events: list[int] = []
            report = runner.run(
                project.sorted_episodes(),
                config,
                on_progress=lambda done, total, ep: progress_events.append((done, total, ep)),
                on_percent=lambda pct, _lbl: percent_events.append(pct),
            )

            self.assertFalse(report.cancelled)
            self.assertEqual(report.succeeded_count, 1)
            self.assertEqual(report.failed_count, 0)
            self.assertEqual(progress_events, [(1, 1, 1)])
            self.assertIn(100, percent_events)

            out_file = out_dir / "Test.Show.S02E01.mkv"
            self.assertTrue(out_file.is_file())

            info = self._probe_full_json(out_file)
            fmt_tags = info.get("format", {}).get("tags", {})
            self.assertEqual(fmt_tags.get("title"), "Test.Show.S02E01")
            self.assertNotIn("comment", fmt_tags)

            audios = [s for s in info["streams"] if s["codec_type"] == "audio"]
            subs = [s for s in info["streams"] if s["codec_type"] == "subtitle"]
            attachments = [s for s in info["streams"] if s["codec_type"] == "attachment"]

            self.assertEqual(len(attachments), 1)
            self.assertEqual(len(audios), 2)
            self.assertEqual([a["tags"]["title"] for a in audios], ["English", "Studio Dub"])
            self.assertEqual([a["tags"]["language"] for a in audios], ["eng", "fas"])
            self.assertEqual([a["disposition"]["default"] for a in audios], [1, 0])

            self.assertEqual(len(subs), 2)
            self.assertEqual([s["tags"]["title"] for s in subs], ["Persian", "English"])
            self.assertEqual([s["tags"]["language"] for s in subs], ["fas", "eng"])
            self.assertEqual([s["codec_name"] for s in subs], ["subrip", "ass"])
            self.assertEqual([s["disposition"]["default"] for s in subs], [1, 0])

            self.assertEqual(list(out_dir.iterdir()), [out_file])

    def test_duplicate_stem_movies_never_overwrite_each_other_in_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out_dir = root / "Out"
            m1 = root / "Inception.2010.720p.mkv"
            m2 = root / "Inception.2010.1080p.mkv"
            for m in (m1, m2):
                self._run_ffmpeg(
                    [
                        "-f",
                        "lavfi",
                        "-i",
                        "color=c=black:s=160x90:d=0.5",
                        "-f",
                        "lavfi",
                        "-i",
                        "sine=frequency=440:duration=0.5",
                        "-c:v",
                        "libx264",
                        "-c:a",
                        "aac",
                        str(m),
                    ]
                )

            project = SeriesProject(prober=probe_media_info)
            project.add_paths([m1, m2], auto_discover_sidecars=False)
            report = BatchMuxRunner().run(
                project.sorted_episodes(),
                project.build_mux_config(output_dir=out_dir),
            )
            self.assertEqual(report.succeeded_count, 2)
            self.assertTrue((out_dir / "Inception (2010).mkv").is_file())
            self.assertTrue((out_dir / "Inception (2010) (2).mkv").is_file())

    def test_standalone_movie_end_to_end_mux(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            movie_dir = root / "Inception"
            movie_dir.mkdir()
            out_dir = root / "Out"

            movie_path = movie_dir / "Inception.2010.1080p.BluRay.mkv"
            self._run_ffmpeg(
                [
                    "-f",
                    "lavfi",
                    "-i",
                    "color=c=black:s=160x90:d=1",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=frequency=440:duration=1",
                    "-map",
                    "0:v:0",
                    "-map",
                    "1:a:0",
                    "-metadata:s:a:0",
                    "language=eng",
                    "-c:v",
                    "libx264",
                    "-t",
                    "1",
                    "-c:a",
                    "aac",
                    str(movie_path),
                ]
            )
            fa_srt = movie_dir / "MySub.srt"
            fa_srt.write_text(
                "1\n00:00:00,100 --> 00:00:00,900\nسلام از فیلم سینمایی\n",
                encoding="utf-8",
            )

            project = SeriesProject(prober=probe_media_info)
            project.add_paths([movie_dir])
            self.assertEqual(project.mode, ProjectMode.MOVIE)

            report = BatchMuxRunner().run(
                project.sorted_episodes(),
                project.build_mux_config(output_dir=out_dir),
            )
            self.assertEqual(report.succeeded_count, 1)
            out_file = out_dir / "Inception (2010).mkv"
            self.assertTrue(out_file.is_file())

            info = self._probe_full_json(out_file)
            self.assertEqual(info["format"]["tags"]["title"], "Inception (2010)")
            subs = [s for s in info["streams"] if s["codec_type"] == "subtitle"]
            self.assertEqual(len(subs), 1)
            self.assertEqual(subs[0]["tags"]["language"], "fas")
            self.assertEqual(subs[0]["tags"]["title"], "Persian")

    def test_two_movies_in_same_folder_mux_with_independent_subtitle_orders(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            movies_dir = root / "Movies"
            movies_dir.mkdir()
            out_dir = root / "Out"

            m1 = movies_dir / "Inception.2010.1080p.mkv"
            m2 = movies_dir / "Interstellar.2014.1080p.mkv"
            for m in (m1, m2):
                self._run_ffmpeg(
                    [
                        "-f",
                        "lavfi",
                        "-i",
                        "color=c=black:s=160x90:d=1",
                        "-f",
                        "lavfi",
                        "-i",
                        "sine=frequency=440:duration=1",
                        "-map",
                        "0:v:0",
                        "-map",
                        "1:a:0",
                        "-metadata:s:a:0",
                        "language=eng",
                        "-c:v",
                        "libx264",
                        "-t",
                        "1",
                        "-c:a",
                        "aac",
                        str(m),
                    ]
                )

            (movies_dir / "Inception.2010.en.srt").write_text(
                "1\n00:00:00,100 --> 00:00:00,900\nInception English\n", encoding="utf-8"
            )
            (movies_dir / "Inception.2010.fa.srt").write_text(
                "1\n00:00:00,100 --> 00:00:00,900\nزیرنویس فارسی اول\n", encoding="utf-8"
            )
            (movies_dir / "Interstellar.2014.en.srt").write_text(
                "1\n00:00:00,100 --> 00:00:00,900\nInterstellar English\n", encoding="utf-8"
            )
            (movies_dir / "Interstellar.2014.fa.srt").write_text(
                "1\n00:00:00,100 --> 00:00:00,900\nزیرنویس فارسی دوم\n", encoding="utf-8"
            )

            project = SeriesProject(prober=probe_media_info)
            project.add_paths([movies_dir])
            self.assertEqual(project.mode, ProjectMode.MOVIE)

            rows = {r.output_filename: r for r in project.get_match_preview()}
            inc = rows["Inception (2010).mkv"]
            inter = rows["Interstellar (2014).mkv"]

            inc_en = next(c.slot_id for c in inc.subtitle_cells if c.language == "eng")
            inc_fa = next(c.slot_id for c in inc.subtitle_cells if c.language == "fas")
            if inc.subtitle_cells[0].slot_id != inc_en:
                project.move_item_slot_by_id(
                    inc.episode_num, MediaKind.SUBTITLE, inc_en, inc_fa
                )

            inter_en = next(c.slot_id for c in inter.subtitle_cells if c.language == "eng")
            inter_fa = next(c.slot_id for c in inter.subtitle_cells if c.language == "fas")
            if inter.subtitle_cells[0].slot_id != inter_fa:
                project.move_item_slot_by_id(
                    inter.episode_num, MediaKind.SUBTITLE, inter_fa, inter_en
                )

            project.set_item_slot_title(inc.episode_num, inc_en, "Inception EN")
            project.set_item_slot_title(inter.episode_num, inter_fa, "Interstellar FA")

            report = BatchMuxRunner().run(
                project.sorted_episodes(),
                project.build_mux_config(output_dir=out_dir),
            )
            self.assertEqual(report.succeeded_count, 2)
            self.assertEqual(report.failed_count, 0)

            inc_info = self._probe_full_json(out_dir / "Inception (2010).mkv")
            inc_subs = [s for s in inc_info["streams"] if s["codec_type"] == "subtitle"]
            self.assertEqual([s["tags"]["language"] for s in inc_subs], ["eng", "fas"])
            self.assertEqual([s["tags"]["title"] for s in inc_subs], ["Inception EN", "Persian"])
            self.assertEqual([s["disposition"]["default"] for s in inc_subs], [1, 0])

            inter_info = self._probe_full_json(out_dir / "Interstellar (2014).mkv")
            inter_subs = [s for s in inter_info["streams"] if s["codec_type"] == "subtitle"]
            self.assertEqual([s["tags"]["language"] for s in inter_subs], ["fas", "eng"])
            self.assertEqual(
                [s["tags"]["title"] for s in inter_subs], ["Interstellar FA", "English"]
            )
            self.assertEqual([s["disposition"]["default"] for s in inter_subs], [1, 0])

    def test_mp4_with_mov_text_subtitle_muxes_cleanly_to_mkv(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sub_srt = root / "en.srt"
            sub_srt.write_text(
                "1\n00:00:00,100 --> 00:00:00,900\nHello MP4!\n", encoding="utf-8"
            )

            mp4_path = root / "Clip.S01E01.mp4"
            self._run_ffmpeg(
                [
                    "-f",
                    "lavfi",
                    "-i",
                    "color=c=black:s=160x90:d=1",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=frequency=440:duration=1",
                    "-i",
                    str(sub_srt),
                    "-map",
                    "0:v:0",
                    "-map",
                    "1:a:0",
                    "-map",
                    "2:s:0",
                    "-c:v",
                    "libx264",
                    "-t",
                    "1",
                    "-c:a",
                    "aac",
                    "-c:s",
                    "mov_text",
                    str(mp4_path),
                ]
            )

            project = SeriesProject(prober=probe_media_info)
            project.add_paths([mp4_path], auto_discover_sidecars=False)
            out_dir = root / "Out"
            report = BatchMuxRunner().run(
                project.sorted_episodes(),
                project.build_mux_config(output_dir=out_dir),
            )
            self.assertEqual(report.succeeded_count, 1)
            self.assertTrue((out_dir / "Clip.S01E01.mkv").is_file())

    def test_cancellation_stops_before_processing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out_dir = root / "Out"
            ep = EpisodeItem(episode_num=1, video_path=root / "nonexistent.mkv")
            project = SeriesProject(prober=probe_media_info)
            project.episodes[1] = ep
            config = project.build_mux_config(output_dir=out_dir)

            cancel_event = threading.Event()
            cancel_event.set()
            report = BatchMuxRunner().run([ep], config, cancel_event=cancel_event)
            self.assertTrue(report.cancelled)
            self.assertEqual(report.total_count, 0)


if __name__ == "__main__":
    unittest.main()
