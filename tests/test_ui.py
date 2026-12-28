"""Headless PySide6 UI tests for SeriesMuxWindow, cards, dialogs, and background workers."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication

    from series_mux.models import InternalStreamInfo, MediaKind
    from series_mux.ui.app import SeriesMuxWindow
    from series_mux.ui.dialogs import HelpAboutDialog
    from series_mux.ui.theme import DARK_THEME, build_palette, build_stylesheet

    HAS_QT = True
except ImportError:
    HAS_QT = False


def _stub_prober(_path: Path):
    audios = [InternalStreamInfo(MediaKind.AUDIO, 0, 1, "aac", "eng", "Original")]
    subs = [InternalStreamInfo(MediaKind.SUBTITLE, 0, 2, "subrip", "eng", "Full")]
    return audios, subs, 10.0


@unittest.skipUnless(HAS_QT, "PySide6 is required for headless UI tests")
class TestHeadlessUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])
        cls._app.setStyle("Fusion")
        cls._app.setPalette(build_palette(DARK_THEME))
        cls._app.setStyleSheet(build_stylesheet(DARK_THEME))

    def test_window_track_edits_commit_without_pressing_enter_and_empty_restores(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            v1 = root / "Show.S01E01.mkv"
            v2 = root / "Show.S01E02.mkv"
            s1 = root / "Show.S01E01.fa.srt"
            v1.write_bytes(b"v1")
            v2.write_bytes(b"v2")
            s1.write_text("1\n00:00:01,000 --> 00:00:02,000\nسلام\n", encoding="utf-8")

            win = SeriesMuxWindow(initial_theme=DARK_THEME)
            win.project._prober = _stub_prober
            win.add_paths_sync([root])

            self.assertIsNotNone(win._master_card)
            assert win._master_card is not None
            sub_rows = win._master_card._rows_by_kind[MediaKind.SUBTITLE]
            self.assertGreaterEqual(len(sub_rows), 2)

            target_row = sub_rows[0]
            # Simulate typing a custom title & language WITHOUT pressing Return/Enter
            target_row.title_edit.setText("Farsi Custom")
            target_row.title_edit.textEdited.emit("Farsi Custom")
            target_row.lang_edit.setText("fa")
            target_row.lang_edit.textEdited.emit("fa")

            # Immediately collapse master card (which destroys & recreates widgets)
            win._toggle_master_expand(False)
            slot = win.project.get_slot(target_row.slot_id)
            assert slot is not None
            self.assertEqual(slot.title, "Farsi Custom")
            self.assertEqual(slot.language, "fas")

            # Re-expand and verify empty edit restores previous valid title
            win._toggle_master_expand(True)
            assert win._master_card is not None
            rebuilt_row = win._master_card._rows_by_kind[MediaKind.SUBTITLE][0]
            rebuilt_row.title_edit.setText("   ")
            rebuilt_row._on_title_finished()
            self.assertEqual(rebuilt_row.title_edit.text(), "Farsi Custom")

            # Verify metadata & chapters checkboxes update project config
            win.clean_meta_cb.setChecked(False)
            win.strip_chapters_cb.setChecked(True)
            self.assertFalse(win.project.strip_global_metadata)
            self.assertTrue(win.project.strip_chapters)

            # Theme toggle & Help dialog smoke check
            win._toggle_theme()
            dlg = HelpAboutDialog(win._theme, parent=win)
            self.assertEqual(dlg.windowTitle(), "Help & About — SeriesMux")
            dlg.close()
            win.close()


if __name__ == "__main__":
    unittest.main()
