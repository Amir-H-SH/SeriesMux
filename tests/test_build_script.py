"""Unit tests for scripts/build_exe.py (PyInstaller command builder & SHA256SUMS)."""

from __future__ import annotations

import hashlib
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

_SCRIPT_PATH = Path(__file__).resolve().parent.parent / "scripts" / "build_exe.py"


def _load_build_module():
    spec = importlib.util.spec_from_file_location("seriesmux_build_exe", _SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestBuildScript(unittest.TestCase):
    def test_resolve_binary_finds_sibling_ffprobe_next_to_ffmpeg(self) -> None:
        mod = _load_build_module()
        with tempfile.TemporaryDirectory() as tmp:
            tools = Path(tmp)
            exe_suffix = ".exe" if os.name == "nt" else ""
            ff = tools / f"ffmpeg{exe_suffix}"
            fp = tools / f"ffprobe{exe_suffix}"
            ff.write_bytes(b"fake-ffmpeg")
            fp.write_bytes(b"fake-ffprobe")

            resolved_ff = mod.resolve_binary(ff, "ffmpeg")
            resolved_fp = mod.resolve_binary(None, "ffprobe", fallback_dir=resolved_ff.parent)
            self.assertEqual(resolved_ff, ff.resolve())
            self.assertEqual(resolved_fp, fp.resolve())

    def test_build_pyinstaller_command_includes_binaries_and_excludes(self) -> None:
        mod = _load_build_module()
        ff = Path("/tmp/ffmpeg")
        fp = Path("/tmp/ffprobe")
        cmd = mod.build_pyinstaller_command(
            name="SeriesMux",
            ffmpeg_path=ff,
            ffprobe_path=fp,
        )
        self.assertIn("--onefile", cmd)
        self.assertIn("--windowed", cmd)
        self.assertIn("series_mux.ui.app", cmd)
        self.assertIn("series_mux.cli", cmd)
        self.assertIn(f"{ff}{os.pathsep}.", cmd)
        self.assertIn(f"{fp}{os.pathsep}.", cmd)
        self.assertIn("PySide6.QtWebEngineCore", cmd)

    def test_write_sha256sums_matches_single_and_multi_artifact_digests(self) -> None:
        mod = _load_build_module()
        with tempfile.TemporaryDirectory() as tmp:
            artifact = Path(tmp) / "SeriesMux.exe"
            payload = b"seriesmux-release-binary-test"
            artifact.write_bytes(payload)

            sums_path, checksum = mod.write_sha256sums(artifact)
            expected = hashlib.sha256(payload).hexdigest()
            self.assertEqual(checksum, expected)
            self.assertEqual(sums_path.name, "SHA256SUMS.txt")
            self.assertEqual(
                sums_path.read_text(encoding="utf-8"),
                f"{expected}  SeriesMux.exe\n",
            )

            cli_artifact = Path(tmp) / "SeriesMux-cli.exe"
            cli_payload = b"seriesmux-cli-binary-test"
            cli_artifact.write_bytes(cli_payload)
            expected_cli = hashlib.sha256(cli_payload).hexdigest()

            sums_path2, first_checksum = mod.write_sha256sums([artifact, cli_artifact])
            self.assertEqual(first_checksum, expected)
            self.assertEqual(
                sums_path2.read_text(encoding="utf-8"),
                f"{expected}  SeriesMux.exe\n{expected_cli}  SeriesMux-cli.exe\n",
            )


if __name__ == "__main__":
    unittest.main()
