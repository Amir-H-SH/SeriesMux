"""Tests for the unified main.py / series_mux.cli command-line interface."""

from __future__ import annotations

import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path

from series_mux.cli import run_cli
from series_mux.media import check_required_binaries, find_binary

HAS_FFMPEG, _ = check_required_binaries()


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg and ffprobe are required for CLI integration tests")
class TestCLI(unittest.TestCase):
    def test_cli_dry_run_and_full_mux(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vid = root / "Dark.S01E01.720p.mkv"
            sub = root / "Dark.S01E01.en.srt"
            out_dir = root / "CLI_Out"

            sub.write_text("1\n00:00:00,100 --> 00:00:00,900\nTick tock.\n", encoding="utf-8")
            subprocess.run(
                [
                    find_binary("ffmpeg"),
                    "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "color=c=black:s=160x90:d=1",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
                    "-c:v", "libx264", "-t", "1", "-c:a", "aac",
                    str(vid),
                ],
                check=True,
                capture_output=True,
            )

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_dry = run_cli([str(vid), "--sub", str(sub), "-o", str(out_dir), "--dry-run"])
            self.assertEqual(rc_dry, 0)
            self.assertIn("Dark.S01E01.mkv", buf.getvalue())
            self.assertFalse(out_dir.exists())

            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc_run = run_cli(
                    [str(vid), "--sub", str(sub), "-n", "Dark", "-s", "1", "-o", str(out_dir)]
                )
            self.assertEqual(rc_run, 0)
            self.assertTrue((out_dir / "Dark.S01E01.mkv").is_file())


if __name__ == "__main__":
    unittest.main()
