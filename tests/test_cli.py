"""Tests for the unified main.py / series_mux.cli command-line interface."""

from __future__ import annotations

import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from main import _ensure_console_streams, classify_launch_args
from series_mux.cli import run_cli
from series_mux.media import check_required_binaries, find_binary, probe_media_details

HAS_FFMPEG, _ = check_required_binaries()


class TestLaunchRouting(unittest.TestCase):
    def test_classify_launch_args_handles_drag_onto_exe_and_cli_flags(self) -> None:
        self.assertEqual(classify_launch_args([]), ("gui", []))
        self.assertEqual(
            classify_launch_args([r"C:\Movies\Inception.mkv"]),
            ("gui", [r"C:\Movies\Inception.mkv"]),
        )
        self.assertEqual(
            classify_launch_args(["--gui", "./Season1"]),
            ("gui", ["./Season1"]),
        )
        self.assertEqual(
            classify_launch_args(["--cli", "./Season1"]),
            ("cli", ["--cli", "./Season1"]),
        )
        self.assertEqual(
            classify_launch_args(["./Season1", "--dry-run"]),
            ("cli", ["./Season1", "--dry-run"]),
        )

    def test_ensure_console_streams_recovers_when_stdio_is_none(self) -> None:
        orig_out, orig_err = sys.stdout, sys.stderr
        try:
            sys.stdout = None  # type: ignore[assignment]
            sys.stderr = None  # type: ignore[assignment]
            _ensure_console_streams()
            self.assertIsNotNone(sys.stdout)
            self.assertIsNotNone(sys.stderr)
            sys.stdout.write("safe\n")
        finally:
            if sys.stdout not in (orig_out, orig_err) and hasattr(sys.stdout, "close"):
                sys.stdout.close()
            if sys.stderr not in (orig_out, orig_err) and hasattr(sys.stderr, "close"):
                sys.stderr.close()
            sys.stdout = orig_out
            sys.stderr = orig_err


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg and ffprobe are required for CLI integration tests")
class TestCLI(unittest.TestCase):
    def test_cli_dry_run_multilang_subs_dedup_and_full_mux(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            season_dir = root / "Dark Season 1"
            season_dir.mkdir()
            fa_dir = season_dir / "fa_subs"
            fa_dir.mkdir()
            mixed_subs = root / "mixed_subs"
            mixed_subs.mkdir()

            vid = season_dir / "Dark.S01E01.720p.mkv"
            fa_sub = fa_dir / "Dark.S01E01.fa.srt"
            en_sub = mixed_subs / "Dark.S01E01.en.srt"
            de_sub = mixed_subs / "Dark.S01E01.de.srt"
            out_dir = root / "CLI_Out"

            fa_sub.write_text(
                "1\n00:00:00,100 --> 00:00:00,900\nتیک تاک.\n", encoding="utf-8"
            )
            en_sub.write_text(
                "1\n00:00:00,100 --> 00:00:00,900\nTick tock.\n", encoding="utf-8"
            )
            de_sub.write_text(
                "1\n00:00:00,100 --> 00:00:00,900\nTick tack in der Höhle.\n",
                encoding="utf-8",
            )
            subprocess.run(
                [
                    find_binary("ffmpeg"),
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=c=black:s=160x90:d=1",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=frequency=440:duration=1",
                    "-c:v",
                    "libx264",
                    "-t",
                    "1",
                    "-c:a",
                    "aac",
                    str(vid),
                ],
                check=True,
                capture_output=True,
            )

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_dry = run_cli(
                    [
                        str(season_dir),
                        "--sub",
                        str(fa_dir),
                        "--sub",
                        str(mixed_subs),
                        "-o",
                        str(out_dir),
                        "--dry-run",
                    ]
                )
            self.assertEqual(rc_dry, 0)
            self.assertIn("Dark.S01E01.mkv", buf.getvalue())
            self.assertFalse(out_dir.exists())

            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc_run = run_cli(
                    [
                        "--cli",
                        str(season_dir),
                        "--sub",
                        str(fa_dir),
                        "--sub",
                        str(mixed_subs),
                        "-n",
                        "Dark",
                        "-s",
                        "1",
                        "--strip-chapters",
                        "-o",
                        str(out_dir),
                    ]
                )
            self.assertEqual(rc_run, 0)
            out_mkv = out_dir / "Dark.S01E01.mkv"
            self.assertTrue(out_mkv.is_file())

            # Verify fa_dir was NOT duplicated and mixed_subs kept BOTH English & German
            _, out_subs, _ = probe_media_details(out_mkv)
            self.assertEqual(sorted(s.language for s in out_subs), ["deu", "eng", "fas"])


if __name__ == "__main__":
    unittest.main()
