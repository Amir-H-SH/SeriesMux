"""Main PySide6 desktop window for SeriesMux (slim app bar, unified workspace, movies & series)."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QSettings, QTimer, QUrl
from PySide6.QtGui import (
    QCloseEvent,
    QColor,
    QDesktopServices,
    QDragEnterEvent,
    QDropEvent,
    QTextCharFormat,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..media import check_required_binaries
from ..models import BatchMuxReport, MediaKind, ProjectMode
from ..parser import AUDIO_EXTENSIONS, SUBTITLE_EXTENSIONS, VIDEO_EXTENSIONS
from ..project import SeriesProject
from .dialogs import HelpAboutDialog
from .theme import (
    ThemeTokens,
    apply_windows_dark_titlebar,
    build_palette,
    build_stylesheet,
    get_theme,
)
from .widgets import EmptyDropZone, MediaItemCard, SeasonMasterCard, extract_local_paths
from .worker import MuxWorker


def _ext_filter(label: str, extensions: frozenset[str]) -> str:
    patterns = " ".join(f"*{ext}" for ext in sorted(extensions))
    return f"{label} ({patterns});;All Files (*)"


class SeriesMuxWindow(QMainWindow):
    """Primary unified desktop window for SeriesMux."""

    def __init__(self, initial_theme: ThemeTokens) -> None:
        super().__init__()
        self.project = SeriesProject()
        self._theme = initial_theme
        self._worker: MuxWorker | None = None
        self._missing_binaries: list[str] = []
        self._last_browse_dir = str(Path.home())

        self._expanded_items: set[int] = set()
        self._master_expanded: bool = True
        self._log_visible: bool = False
        self._unread_log_alerts: int = 0
        self._log_entries: list[str] = []

        self._master_card: SeasonMasterCard | None = None
        self._item_cards: list[MediaItemCard] = []
        self._meta_timer = QTimer(self)
        self._meta_timer.setSingleShot(True)
        self._meta_timer.setInterval(150)
        self._meta_timer.timeout.connect(self._refresh_item_cards_only)

        self.setWindowTitle(f"SeriesMux v{__version__}")
        self.resize(980, 680)
        self.setMinimumSize(780, 540)
        self.setAcceptDrops(True)

        self._build_ui()
        self._update_theme_button_label()
        self._check_ffmpeg_on_startup()
        self._refresh_ui()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        apply_windows_dark_titlebar(int(self.winId()), dark=self._theme.is_dark)

    def _build_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 1. Slim App Header Bar (app name, subtle summary, theme toggle, Help)
        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_layout = QHBoxLayout(top_bar)
        top_layout.setContentsMargins(16, 7, 14, 7)
        top_layout.setSpacing(8)

        title_lbl = QLabel("SeriesMux")
        title_lbl.setObjectName("AppTitle")
        top_layout.addWidget(title_lbl)

        self.summary_lbl = QLabel("Movies & TV Series")
        self.summary_lbl.setObjectName("SubtleSummary")
        top_layout.addWidget(self.summary_lbl)
        top_layout.addStretch(1)

        self.theme_btn = QPushButton()
        self.theme_btn.setObjectName("ToolBtn")
        self.theme_btn.clicked.connect(self._toggle_theme)
        top_layout.addWidget(self.theme_btn)

        self.help_btn = QPushButton("?  Help")
        self.help_btn.setObjectName("ToolBtn")
        self.help_btn.setToolTip("Quick Guide & About SeriesMux")
        self.help_btn.clicked.connect(self._open_help_dialog)
        top_layout.addWidget(self.help_btn)

        root.addWidget(top_bar)

        # 2. Workspace Action Strip (+ Folder, + Files, Clear, and contextual Series/Season fields)
        action_strip = QFrame()
        action_strip.setObjectName("ActionStrip")
        action_layout = QHBoxLayout(action_strip)
        action_layout.setContentsMargins(16, 7, 16, 7)
        action_layout.setSpacing(8)

        self.add_folder_btn = QPushButton("+ Folder")
        self.add_folder_btn.setToolTip("Add a movie folder or TV season folder")
        self.add_folder_btn.clicked.connect(self._browse_add_folder)
        action_layout.addWidget(self.add_folder_btn)

        self.add_files_btn = QPushButton("+ Files")
        self.add_files_btn.setToolTip("Add video, audio, or subtitle files from any folder")
        self.add_files_btn.clicked.connect(self._browse_add_files)
        action_layout.addWidget(self.add_files_btn)

        self.clear_btn = QPushButton("Clear")
        self.clear_btn.setObjectName("GhostBtn")
        self.clear_btn.setToolTip("Clear all loaded items")
        self.clear_btn.clicked.connect(self._clear_project)
        action_layout.addWidget(self.clear_btn)

        action_layout.addStretch(1)

        self.series_lbl = QLabel("Series:")
        self.series_lbl.setObjectName("SubtleSummary")
        action_layout.addWidget(self.series_lbl)

        self.series_edit = QLineEdit(self.project.series_name)
        self.series_edit.setFixedWidth(185)
        self.series_edit.setPlaceholderText("e.g. Friends")
        self.series_edit.textChanged.connect(self._on_metadata_changed)
        action_layout.addWidget(self.series_edit)

        self.season_lbl = QLabel("Season:")
        self.season_lbl.setObjectName("SubtleSummary")
        action_layout.addWidget(self.season_lbl)

        self.season_spin = QSpinBox()
        self.season_spin.setRange(0, 99)
        self.season_spin.setValue(self.project.season_num)
        self.season_spin.setFixedWidth(60)
        self.season_spin.valueChanged.connect(self._on_metadata_changed)
        action_layout.addWidget(self.season_spin)

        root.addWidget(action_strip)

        # 3. Unified Center Workspace (EmptyDropZone or Single Scrollable Accordion List)
        workspace_wrap = QWidget()
        ws_layout = QVBoxLayout(workspace_wrap)
        ws_layout.setContentsMargins(16, 12, 16, 12)
        ws_layout.setSpacing(0)

        self.workspace_stack = QStackedWidget()

        self.empty_drop_zone = EmptyDropZone()
        self.empty_drop_zone.paths_dropped.connect(self._handle_added_paths)
        self.empty_drop_zone.add_folder_clicked.connect(self._browse_add_folder)
        self.empty_drop_zone.add_files_clicked.connect(self._browse_add_files)
        self.workspace_stack.addWidget(self.empty_drop_zone)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)

        self.cards_container = QWidget()
        self.cards_container.setObjectName("ScrollContainer")
        self.cards_layout = QVBoxLayout(self.cards_container)
        self.cards_layout.setContentsMargins(0, 0, 4, 0)
        self.cards_layout.setSpacing(8)
        self.cards_layout.addStretch(1)

        self.scroll_area.setWidget(self.cards_container)
        self.workspace_stack.addWidget(self.scroll_area)

        ws_layout.addWidget(self.workspace_stack, stretch=1)
        root.addWidget(workspace_wrap, stretch=1)

        # 4. Compact Bottom Output & Action Bar + Collapsible Activity Log Drawer
        bottom_bar = QFrame()
        bottom_bar.setObjectName("BottomBar")
        bottom_layout = QVBoxLayout(bottom_bar)
        bottom_layout.setContentsMargins(16, 10, 16, 10)
        bottom_layout.setSpacing(8)

        out_row = QHBoxLayout()
        out_row.setSpacing(8)

        out_lbl = QLabel("Output:")
        out_lbl.setObjectName("SubtleSummary")
        out_row.addWidget(out_lbl)

        self.output_edit = QLineEdit()
        self.output_edit.setReadOnly(True)
        self.output_edit.setPlaceholderText("Auto-selected beside source video")
        out_row.addWidget(self.output_edit, stretch=1)

        self.browse_out_btn = QPushButton("Browse...")
        self.browse_out_btn.clicked.connect(self._browse_output_dir)
        out_row.addWidget(self.browse_out_btn)

        self.open_out_btn = QPushButton("Open Folder")
        self.open_out_btn.setToolTip("Open output folder in file manager")
        self.open_out_btn.clicked.connect(self._open_output_dir)
        out_row.addWidget(self.open_out_btn)

        bottom_layout.addLayout(out_row)

        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(8)

        self.start_btn = QPushButton("Start Muxing")
        self.start_btn.setObjectName("PrimaryBtn")
        self.start_btn.setMinimumWidth(160)
        self.start_btn.clicked.connect(self._confirm_and_start)
        ctrl_row.addWidget(self.start_btn)

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("DangerBtn")
        self.cancel_btn.setVisible(False)
        self.cancel_btn.clicked.connect(self._cancel_mux)
        ctrl_row.addWidget(self.cancel_btn)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("%p%")
        ctrl_row.addWidget(self.progress_bar, stretch=1)

        self.log_toggle_btn = QPushButton("Log ▸")
        self.log_toggle_btn.setObjectName("ToolBtn")
        self.log_toggle_btn.setToolTip("Show or hide activity log")
        self.log_toggle_btn.clicked.connect(self._toggle_log_drawer)
        ctrl_row.addWidget(self.log_toggle_btn)

        bottom_layout.addLayout(ctrl_row)

        self.log_box = QPlainTextEdit()
        self.log_box.setObjectName("LogBox")
        self.log_box.setReadOnly(True)
        self.log_box.setMaximumBlockCount(1000)
        self.log_box.setFixedHeight(135)
        self.log_box.setPlaceholderText("Activity log...")
        self.log_box.setVisible(False)
        bottom_layout.addWidget(self.log_box)

        root.addWidget(bottom_bar)

    # ------------------------------------------------------------------
    # Theme & Help Dialog
    # ------------------------------------------------------------------
    def _update_theme_button_label(self) -> None:
        if self._theme.is_dark:
            self.theme_btn.setText("☀  Light")
            self.theme_btn.setToolTip("Switch to Light theme")
        else:
            self.theme_btn.setText("☾  Dark")
            self.theme_btn.setToolTip("Switch to Dark theme")

    def _toggle_theme(self) -> None:
        next_name = "light" if self._theme.is_dark else "dark"
        self._theme = get_theme(next_name)

        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.setPalette(build_palette(self._theme))
            app.setStyleSheet(build_stylesheet(self._theme))

        apply_windows_dark_titlebar(int(self.winId()), dark=self._theme.is_dark)
        self._update_theme_button_label()
        self._recolor_log_entries()

        settings = QSettings("SeriesMux", "SeriesMux")
        settings.setValue("theme", self._theme.name)

    def _open_help_dialog(self) -> None:
        dlg = HelpAboutDialog(self._theme, parent=self)
        dlg.exec()

    # ------------------------------------------------------------------
    # Collapsible Activity Log
    # ------------------------------------------------------------------
    def _toggle_log_drawer(self) -> None:
        self._set_log_visible(not self._log_visible)

    def _set_log_visible(self, visible: bool) -> None:
        self._log_visible = visible
        self.log_box.setVisible(visible)
        if visible:
            self._unread_log_alerts = 0
            self.log_box.ensureCursorVisible()
        self._update_log_toggle_label()

    def _update_log_toggle_label(self) -> None:
        arrow = "▾" if self._log_visible else "▸"
        if not self._log_visible and self._unread_log_alerts > 0:
            self.log_toggle_btn.setText(f"Log ({self._unread_log_alerts}) {arrow}")
        else:
            self.log_toggle_btn.setText(f"Log {arrow}")

    def _log_color_for(self, message: str) -> str:
        stripped = message.lstrip()
        if stripped.startswith(("[+]", "[DONE]")):
            return self._theme.status_ok
        if stripped.startswith("[!]"):
            lower = stripped.lower()
            if any(w in lower for w in ("error", "failed", "missing", "not found")):
                return self._theme.status_err
            return self._theme.status_warn
        if stripped.startswith("[*]"):
            return self._theme.text_primary
        return self._theme.text_secondary

    def _append_log_line(self, message: str) -> None:
        cursor = self.log_box.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(self._log_color_for(message)))
        cursor.setCharFormat(fmt)
        if self.log_box.document().characterCount() > 1:
            cursor.insertText("\n")
        cursor.insertText(message)
        self.log_box.setTextCursor(cursor)
        self.log_box.ensureCursorVisible()

    def _recolor_log_entries(self) -> None:
        self.log_box.clear()
        for entry in self._log_entries:
            self._append_log_line(entry)

    def _log(self, message: str) -> None:
        self._log_entries.append(message)
        if len(self._log_entries) > 1000:
            self._log_entries = self._log_entries[-1000:]
        self._append_log_line(message)

        stripped = message.lstrip()
        if stripped.startswith("[!]") and not self._log_visible:
            self._unread_log_alerts += 1
            self._update_log_toggle_label()

    def _check_ffmpeg_on_startup(self) -> None:
        ok, missing = check_required_binaries()
        self._missing_binaries = [] if ok else list(missing)
        if not ok:
            missing_str = ", ".join(missing)
            self._log(
                f"[!] Missing binaries: {missing_str}. "
                "Install FFmpeg (e.g. 'sudo apt install ffmpeg') or place binaries beside the app."
            )

    # ------------------------------------------------------------------
    # Global Window Drag & Drop
    # ------------------------------------------------------------------
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if extract_local_paths(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        paths = extract_local_paths(event.mimeData())
        if paths:
            self._handle_added_paths(paths)
            event.acceptProposedAction()
        else:
            event.ignore()

    # ------------------------------------------------------------------
    # File / Folder Browsing
    # ------------------------------------------------------------------
    def _browse_add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, "Select Movie or Season Folder", self._last_browse_dir
        )
        if folder:
            self._last_browse_dir = folder
            self._handle_added_paths([Path(folder)])

    def _browse_add_files(self) -> None:
        all_exts = VIDEO_EXTENSIONS | AUDIO_EXTENSIONS | SUBTITLE_EXTENSIONS
        flt = (
            f"{_ext_filter('All Supported Media', all_exts)};;"
            f"{_ext_filter('Video Files', VIDEO_EXTENSIONS)};;"
            f"{_ext_filter('Subtitle Files', SUBTITLE_EXTENSIONS)};;"
            f"{_ext_filter('Audio Files', AUDIO_EXTENSIONS)}"
        )
        files, _ = QFileDialog.getOpenFileNames(
            self, "Select Video, Audio, or Subtitle Files", self._last_browse_dir, flt
        )
        if files:
            self._last_browse_dir = str(Path(files[0]).parent)
            self._handle_added_paths([Path(f) for f in files])

    def _browse_add_track_folder(self, kind: MediaKind) -> None:
        label = "Audio / Dub" if kind == MediaKind.AUDIO else "Subtitle"
        folder = QFileDialog.getExistingDirectory(
            self, f"Select External {label} Folder", self._last_browse_dir
        )
        if folder:
            self._last_browse_dir = folder
            self._handle_external_track_source(kind, [Path(folder)])

    def _browse_add_track_files(self, kind: MediaKind) -> None:
        if kind == MediaKind.AUDIO:
            flt = _ext_filter("Audio Files", AUDIO_EXTENSIONS)
            title = "Select External Audio / Dub Files"
        else:
            flt = _ext_filter("Subtitle Files", SUBTITLE_EXTENSIONS)
            title = "Select External Subtitle Files"

        files, _ = QFileDialog.getOpenFileNames(self, title, self._last_browse_dir, flt)
        if files:
            self._last_browse_dir = str(Path(files[0]).parent)
            self._handle_external_track_source(kind, [Path(f) for f in files])

    def _browse_output_dir(self) -> None:
        start = str(self.project.output_dir) if self.project.output_dir else self._last_browse_dir
        folder = QFileDialog.getExistingDirectory(self, "Select Output Folder", start)
        if folder:
            self.project.output_dir = Path(folder)
            self.output_edit.setText(folder)

    def _open_output_dir(self) -> None:
        target = self.project.output_dir
        if target is None:
            return
        target.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    def _clear_project(self) -> None:
        if self._is_busy():
            return
        self.project.clear()
        self._expanded_items.clear()
        self._master_expanded = True
        self._log_entries.clear()
        self.log_box.clear()
        self._unread_log_alerts = 0
        self._update_log_toggle_label()
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("%p%")
        self._sync_metadata_inputs()
        self._refresh_ui()
        self._log("[i] Project cleared.")

    # ------------------------------------------------------------------
    # Project Mutations
    # ------------------------------------------------------------------
    def _handle_added_paths(self, paths: list[Path]) -> None:
        if self._is_busy():
            return
        had_items_before = bool(self.project.episodes)
        report = self.project.add_paths(paths, auto_discover_sidecars=True)

        if report.added_movies:
            self._log(f"[+] Added {len(report.added_movies)} movie/video file(s).")
        if report.added_episodes:
            self._log(f"[+] Added {len(report.added_episodes)} episode(s).")
        if report.replaced_episodes:
            self._log(f"[i] Updated {len(report.replaced_episodes)} existing item(s).")
        if report.matched_external_count:
            self._log(f"[+] Matched {report.matched_external_count} external track file(s).")
        if report.unmatched_external_files:
            names = ", ".join(p.name for p in report.unmatched_external_files[:3])
            self._log(
                f"[!] {len(report.unmatched_external_files)} external file(s) could not auto-match "
                f"({names}). Drag them directly onto a movie or episode card."
            )
        for warning in report.warnings:
            self._log(f"[!] {warning}")

        if not had_items_before and len(self.project.episodes) == 1:
            only_key = next(iter(self.project.episodes))
            self._expanded_items = {only_key}
        elif len(self.project.episodes) > 1 and not had_items_before:
            self._expanded_items.clear()
            self._master_expanded = True

        self._sync_metadata_inputs()
        self._refresh_ui()

    def _handle_external_track_source(self, kind: MediaKind, paths: list[Path]) -> None:
        if self._is_busy():
            return
        slot, unmatched = self.project.add_external_track_source(paths, kind=kind)
        if slot is None:
            self._log(f"[!] No supported {kind.value} files found.")
            return
        self._log(
            f"[+] Loaded {kind.value} track '{slot.title}' ({slot.language}): "
            f"{len(slot.episode_files)} matched."
        )
        if unmatched:
            self._log(
                f"[!] {len(unmatched)} file(s) could not auto-match. "
                "Drop them directly onto the target movie or episode card."
            )
        self._refresh_ui()

    def _handle_drop_on_item(self, item_key: int, paths: list[Path], slot_id: str | None = None) -> None:
        if self._is_busy():
            return
        for path in paths:
            try:
                slot = self.project.attach_file_to_episode(item_key, path, slot_id=slot_id)
                item = self.project.episodes.get(item_key)
                target_label = (
                    item.video_path.name
                    if item and item.is_standalone
                    else f"E{item_key:02d}"
                )
                self._log(
                    f"[+] Attached '{path.name}' -> {target_label} [{slot.kind.value}: {slot.title}]"
                )
            except (KeyError, ValueError) as exc:
                self._log(f"[!] {exc}")
        self._expanded_items.add(item_key)
        self._refresh_ui()

    def _attach_file_dialog(
        self,
        item_key: int,
        kind: MediaKind | None,
        slot_id: str | None,
    ) -> None:
        if self._is_busy():
            return
        if kind == MediaKind.AUDIO:
            flt = _ext_filter("Audio Files", AUDIO_EXTENSIONS)
            title = "Attach Audio / Dub File"
        elif kind == MediaKind.SUBTITLE:
            flt = _ext_filter("Subtitle Files", SUBTITLE_EXTENSIONS)
            title = "Attach Subtitle File"
        else:
            flt = (
                f"{_ext_filter('Audio & Subtitle Files', AUDIO_EXTENSIONS | SUBTITLE_EXTENSIONS)};;"
                f"{_ext_filter('Subtitle Files', SUBTITLE_EXTENSIONS)};;"
                f"{_ext_filter('Audio Files', AUDIO_EXTENSIONS)}"
            )
            title = "Attach Audio or Subtitle File"

        file_str, _ = QFileDialog.getOpenFileName(self, title, self._last_browse_dir, flt)
        if file_str:
            self._last_browse_dir = str(Path(file_str).parent)
            self._handle_drop_on_item(item_key, [Path(file_str)], slot_id=slot_id)

    def _detach_item_file(self, item_key: int, slot_id: str) -> None:
        if self._is_busy():
            return
        if self.project.detach_episode_file(item_key, slot_id):
            self._log("[i] Detached external track.")
            self._refresh_ui()

    def _rename_item_dialog(self, item_key: int) -> None:
        if self._is_busy() or item_key not in self.project.episodes:
            return
        rows = {r.episode_num: r for r in self.project.get_match_preview()}
        current_stem = Path(rows[item_key].output_filename).stem
        new_name, ok = QInputDialog.getText(
            self,
            "Rename Output File",
            "Output filename (without .mkv extension):",
            QLineEdit.EchoMode.Normal,
            current_stem,
        )
        if not ok:
            return
        try:
            final_stem = self.project.rename_item_output(item_key, new_name)
            self._log(f"[i] Output renamed to '{final_stem}.mkv'.")
            self._refresh_ui()
        except KeyError as exc:
            self._log(f"[!] {exc}")

    def _renumber_item_dialog(self, old_num: int) -> None:
        if self._is_busy() or old_num not in self.project.episodes:
            return
        item = self.project.episodes[old_num]
        default_val = 1 if item.is_standalone else old_num
        new_num, ok = QInputDialog.getInt(
            self,
            "Episode Number",
            "Enter episode number:",
            default_val,
            0,
            999,
            1,
        )
        if not ok:
            return
        try:
            was_expanded = old_num in self._expanded_items
            self.project.renumber_episode(old_num, new_num)
            self._expanded_items.discard(old_num)
            if was_expanded:
                self._expanded_items.add(new_num)
            self._log(f"[i] Assigned episode number E{new_num:02d}.")
            self._sync_metadata_inputs()
            self._refresh_ui()
        except (KeyError, ValueError) as exc:
            QMessageBox.warning(self, "Cannot Assign Episode Number", str(exc))

    def _remove_item(self, item_key: int) -> None:
        if self._is_busy():
            return
        if self.project.remove_episode(item_key):
            self._expanded_items.discard(item_key)
            self._log("[i] Removed item from project.")
            self._sync_metadata_inputs()
            self._refresh_ui()

    # Global (Season Master) slot handlers
    def _move_slot_global(self, kind: MediaKind, source_id: str, target_id: str) -> None:
        if self._is_busy():
            return
        self.project.move_slot_by_id(kind, source_id, target_id)
        self._refresh_ui()

    def _toggle_slot_all(self, slot_id: str, enabled: bool) -> None:
        if self._is_busy():
            return
        if self.project.set_slot_enabled_all(slot_id, enabled):
            self._refresh_ui()

    def _rename_slot_global(self, slot_id: str, new_title: str) -> None:
        if self.project.set_slot_title_all(slot_id, new_title):
            if self.project.show_season_master:
                self._refresh_item_cards_only()

    def _change_slot_lang_global(self, slot_id: str, new_lang: str) -> None:
        normalized = self.project.set_slot_lang_all(slot_id, new_lang)
        if normalized is None:
            return
        if self._master_card is not None:
            self._master_card.update_slot_lang_field(slot_id, normalized)
        if self.project.show_season_master:
            self._refresh_item_cards_only()

    def _remove_slot_global(self, slot_id: str) -> None:
        if self._is_busy():
            return
        if self.project.remove_slot(slot_id):
            self._refresh_ui()

    # Per-item (Movie or single-episode) independent handlers
    def _move_item_slot(self, item_key: int, kind: MediaKind, source_id: str, target_id: str) -> None:
        if self._is_busy():
            return
        self.project.move_item_slot_by_id(item_key, kind, source_id, target_id)
        self._refresh_ui()

    def _toggle_item_slot(self, item_key: int, slot_id: str, enabled: bool) -> None:
        if self._is_busy():
            return
        if self.project.set_item_slot_enabled(item_key, slot_id, enabled):
            self._refresh_ui()

    def _rename_item_slot(self, item_key: int, slot_id: str, new_title: str) -> None:
        self.project.set_item_slot_title(item_key, slot_id, new_title)

    def _change_item_slot_lang(self, item_key: int, slot_id: str, new_lang: str) -> None:
        normalized = self.project.set_item_slot_lang(item_key, slot_id, new_lang)
        if normalized is None:
            return
        for card in self._item_cards:
            if card.episode_num == item_key:
                card.update_slot_lang_field(slot_id, normalized)
                break

    def _toggle_master_expand(self, expanded: bool) -> None:
        self._master_expanded = expanded
        self._refresh_ui()

    def _toggle_item_expand(self, item_key: int, expanded: bool) -> None:
        if expanded:
            self._expanded_items.add(item_key)
        else:
            self._expanded_items.discard(item_key)
        self._refresh_ui()

    def _on_metadata_changed(self) -> None:
        self.project.series_name = self.series_edit.text().strip() or "Series"
        self.project.season_num = self.season_spin.value()
        self._meta_timer.start()

    # ------------------------------------------------------------------
    # Unified UI Rendering (Scroll-Preserving)
    # ------------------------------------------------------------------
    def _sync_metadata_inputs(self) -> None:
        self.series_edit.blockSignals(True)
        self.season_spin.blockSignals(True)
        self.series_edit.setText(self.project.series_name)
        self.season_spin.setValue(self.project.season_num)
        self.series_edit.blockSignals(False)
        self.season_spin.blockSignals(False)
        self.output_edit.setText(str(self.project.output_dir) if self.project.output_dir else "")

    def _create_item_card(self, row, slots_by_id, inline_full: bool) -> MediaItemCard:
        card = MediaItemCard(
            row=row,
            slots_by_id=slots_by_id,
            expanded=(row.episode_num in self._expanded_items),
            inline_full_controls=inline_full,
            parent=self.cards_container,
        )
        card.expand_toggled.connect(self._toggle_item_expand)
        card.paths_dropped.connect(self._handle_added_paths)
        card.files_dropped_on_item.connect(
            lambda ep, paths: self._handle_drop_on_item(ep, paths)
        )
        card.attach_dialog_requested.connect(self._attach_file_dialog)
        card.detach_requested.connect(self._detach_item_file)
        card.item_slot_toggled.connect(self._toggle_item_slot)
        card.item_slot_moved.connect(self._move_item_slot)
        card.item_slot_title_changed.connect(self._rename_item_slot)
        card.item_slot_lang_changed.connect(self._change_item_slot_lang)
        card.rename_requested.connect(self._rename_item_dialog)
        card.renumber_requested.connect(self._renumber_item_dialog)
        card.remove_requested.connect(self._remove_item)
        return card

    def _refresh_item_cards_only(self) -> None:
        """Rebuild MediaItemCards without touching SeasonMasterCard (preserves keyboard focus)."""
        if not self.project.episodes:
            return
        vbar = self.scroll_area.verticalScrollBar()
        saved_scroll = vbar.value()

        for old_card in self._item_cards:
            self.cards_layout.removeWidget(old_card)
            old_card.deleteLater()
        self._item_cards.clear()

        if self.cards_layout.count() > 0:
            last_item = self.cards_layout.itemAt(self.cards_layout.count() - 1)
            if last_item is not None and last_item.widget() is None:
                self.cards_layout.takeAt(self.cards_layout.count() - 1)

        rows = self.project.get_match_preview()
        slots_by_id = {s.slot_id: s for s in (*self.project.audio_slots, *self.project.subtitle_slots)}
        inline_full = not self.project.show_season_master

        for row in rows:
            card = self._create_item_card(row, slots_by_id, inline_full)
            self.cards_layout.addWidget(card)
            self._item_cards.append(card)
        self.cards_layout.addStretch(1)
        QTimer.singleShot(0, lambda pos=saved_scroll: vbar.setValue(pos))

    def _refresh_ui(self) -> None:
        vbar = self.scroll_area.verticalScrollBar()
        saved_scroll = vbar.value()

        item_count = len(self.project.episodes)
        is_series = self.project.mode == ProjectMode.SERIES

        for w in (self.series_lbl, self.series_edit, self.season_lbl, self.season_spin):
            w.setVisible(is_series)

        self.workspace_stack.setCurrentIndex(1 if item_count > 0 else 0)
        self.clear_btn.setEnabled(item_count > 0 and not self._is_busy())
        self.open_out_btn.setEnabled(self.project.output_dir is not None)

        self._master_card = None
        self._item_cards.clear()
        while self.cards_layout.count():
            item = self.cards_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        rows = self.project.get_match_preview()
        slots_by_id = {s.slot_id: s for s in (*self.project.audio_slots, *self.project.subtitle_slots)}

        if item_count > 0:
            show_master = self.project.show_season_master
            if show_master:
                master = SeasonMasterCard(
                    audio_slots=self.project.audio_slots,
                    subtitle_slots=self.project.subtitle_slots,
                    episode_count=item_count,
                    expanded=self._master_expanded,
                    parent=self.cards_container,
                )
                master.expand_toggled.connect(self._toggle_master_expand)
                master.add_track_folder_requested.connect(self._browse_add_track_folder)
                master.add_track_files_requested.connect(self._browse_add_track_files)
                master.paths_dropped.connect(self._handle_added_paths)
                master.slot_moved.connect(self._move_slot_global)
                master.slot_toggled.connect(self._toggle_slot_all)
                master.slot_title_changed.connect(self._rename_slot_global)
                master.slot_lang_changed.connect(self._change_slot_lang_global)
                master.slot_removed.connect(self._remove_slot_global)
                self.cards_layout.addWidget(master)
                self._master_card = master

            inline_full = not show_master
            for row in rows:
                card = self._create_item_card(row, slots_by_id, inline_full)
                self.cards_layout.addWidget(card)
                self._item_cards.append(card)

        self.cards_layout.addStretch(1)

        missing_items = sum(1 for r in rows if r.has_missing_tracks)
        if self._missing_binaries and item_count == 0:
            self.summary_lbl.setText(f"Missing: {', '.join(self._missing_binaries)}")
            self.summary_lbl.setProperty("status", "error")
            self.start_btn.setText("Start Muxing")
            self.start_btn.setEnabled(False)
        elif item_count == 0:
            self.summary_lbl.setText("Movies & TV Series")
            self.summary_lbl.setProperty("status", "muted")
            self.start_btn.setText("Start Muxing")
            self.start_btn.setEnabled(False)
        else:
            if self.project.mode == ProjectMode.MOVIE:
                noun = "Movie" if item_count == 1 else "Movies"
            else:
                noun = "Episode" if item_count == 1 else "Episodes"
            warn = f" · {missing_items} missing tracks" if missing_items else ""
            self.summary_lbl.setText(f"{item_count} {noun}{warn}")
            self.summary_lbl.setProperty("status", "warn" if missing_items else "muted")
            self.start_btn.setText(
                "Start Muxing" if item_count == 1 else f"Start Muxing ({item_count} {noun})"
            )
            self.start_btn.setEnabled(not self._is_busy())

        self.summary_lbl.style().unpolish(self.summary_lbl)
        self.summary_lbl.style().polish(self.summary_lbl)

        QTimer.singleShot(0, lambda pos=saved_scroll: vbar.setValue(pos))

    # ------------------------------------------------------------------
    # Batch Execution & Cancellation
    # ------------------------------------------------------------------
    def _is_busy(self) -> bool:
        return self._worker is not None and self._worker.isRunning()

    def _set_controls_busy(self, busy: bool) -> None:
        for w in (
            self.add_folder_btn,
            self.add_files_btn,
            self.clear_btn,
            self.series_edit,
            self.season_spin,
            self.browse_out_btn,
            self.cards_container,
        ):
            w.setEnabled(not busy)
        self.start_btn.setEnabled(not busy and len(self.project.episodes) > 0)
        self.cancel_btn.setVisible(busy)
        self.cancel_btn.setEnabled(busy)

    def _confirm_and_start(self) -> None:
        if not self.project.episodes or self._is_busy():
            return

        ok_bins, missing = check_required_binaries()
        if not ok_bins:
            QMessageBox.critical(
                self,
                "FFmpeg Not Found",
                f"Missing required binaries: {', '.join(missing)}.\n\n"
                "Install FFmpeg or place ffmpeg & ffprobe next to SeriesMux.",
            )
            return

        if self.project.output_dir is None:
            self._browse_output_dir()
            if self.project.output_dir is None:
                return

        rows = self.project.get_match_preview()
        missing_count = sum(1 for r in rows if r.has_missing_tracks)
        noun = "movie(s)" if self.project.mode == ProjectMode.MOVIE else "episode(s)"
        warn_line = (
            f"\nNote: {missing_count} item(s) have one or more missing enabled tracks.\n"
            if missing_count
            else ""
        )
        summary = (
            f"Items  : {len(rows)} {noun} (First: {rows[0].output_filename})\n"
            f"Output : {self.project.output_dir}\n"
            f"{warn_line}\nStart muxing now?"
        )
        ans = QMessageBox.question(
            self,
            "Confirm Mux",
            summary,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return

        config = self.project.build_mux_config()
        episodes = self.project.sorted_episodes()

        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("0%")
        self._set_controls_busy(True)
        self.start_btn.setText("Muxing...")

        self._worker = MuxWorker(episodes=episodes, config=config, parent=self)
        self._worker.log_emitted.connect(self._log)
        self._worker.progress_updated.connect(self._on_progress_updated)
        self._worker.finished_report.connect(self._on_batch_finished)
        self._worker.start()

    def _cancel_mux(self) -> None:
        if self._worker and self._worker.isRunning():
            self.cancel_btn.setEnabled(False)
            self._log("[!] Cancelling active FFmpeg job...")
            self._worker.cancel()

    def _on_progress_updated(self, completed: int, total: int, _episode_num: int) -> None:
        pct = int((completed / total) * 100) if total > 0 else 0
        self.progress_bar.setValue(pct)
        self.progress_bar.setFormat(f"{completed}/{total} ({pct}%)")

    def _on_batch_finished(self, report: BatchMuxReport) -> None:
        self._set_controls_busy(False)
        self._refresh_ui()

        if report.cancelled:
            self.progress_bar.setFormat("Cancelled")
            QMessageBox.information(
                self,
                "Muxing Cancelled",
                f"Cancelled after completing {report.succeeded_count} item(s).",
            )
        elif report.failed_count > 0:
            self._set_log_visible(True)
            QMessageBox.warning(
                self,
                "Finished With Errors",
                f"Completed {report.succeeded_count} item(s), "
                f"{report.failed_count} failed. Details are shown in the log below.",
            )
        else:
            self.progress_bar.setValue(100)
            self.progress_bar.setFormat("Done (100%)")
            QMessageBox.information(
                self,
                "Done",
                f"Successfully muxed {report.succeeded_count} file(s) to:\n"
                f"{self.project.output_dir}",
            )

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._is_busy():
            ans = QMessageBox.question(
                self,
                "Muxing In Progress",
                "FFmpeg is still running. Cancel the current job and exit?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            if self._worker is not None:
                self._worker.cancel()
                self._worker.wait(5000)
        event.accept()


def run_gui() -> int:
    """Launch the SeriesMux PySide6 desktop application."""
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName("SeriesMux")
    app.setApplicationVersion(__version__)

    settings = QSettings("SeriesMux", "SeriesMux")
    saved_theme = str(settings.value("theme", "dark"))
    theme = get_theme(saved_theme)
    app.setPalette(build_palette(theme))
    app.setStyleSheet(build_stylesheet(theme))

    window = SeriesMuxWindow(initial_theme=theme)
    window.show()
    return app.exec()
