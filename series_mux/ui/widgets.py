"""Unified accordion PySide6 widgets for SeriesMux (Season Master + Movie/Episode cards)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QMimeData, QPoint, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QDrag,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDragMoveEvent,
    QDropEvent,
    QMouseEvent,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..models import (
    EpisodeMatchRow,
    MatchStatus,
    MediaKind,
    SlotMatchCell,
    TrackOrigin,
    TrackSlot,
)
from ..parser import classify_media_path

_SLOT_MIME_TYPE = "application/x-seriesmux-slot"


def extract_local_paths(mime: QMimeData) -> list[Path]:
    """Extract existing local file/folder Paths from a Qt QMimeData object."""
    if not mime.hasUrls():
        return []
    paths: list[Path] = []
    for url in mime.urls():
        if url.isLocalFile():
            local = url.toLocalFile()
            if local:
                paths.append(Path(local))
    return paths


def is_direct_track_drop(paths: list[Path]) -> bool:
    """Return True if every dropped path is an audio or subtitle file (not video/folder)."""
    return bool(paths) and all(
        p.is_file() and classify_media_path(p) in {MediaKind.AUDIO, MediaKind.SUBTITLE}
        for p in paths
    )


def _refresh_widget_style(widget: QWidget) -> None:
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def _parse_slot_drag(mime: QMimeData, expected_owner: str) -> tuple[MediaKind, str] | None:
    """Parse owner-scoped slot drag payload, returning `(MediaKind, slot_id)` if owned."""
    if not mime.hasFormat(_SLOT_MIME_TYPE):
        return None
    payload = bytes(mime.data(_SLOT_MIME_TYPE)).decode("utf-8", errors="ignore")
    parts = payload.split("|", 2)
    if len(parts) != 3 or parts[0] != expected_owner:
        return None
    try:
        return MediaKind(parts[1]), parts[2]
    except ValueError:
        return None


class _DragHandleLabel(QLabel):
    """Subtle grip handle initiating an owner-scoped slot-reorder QDrag."""

    def __init__(
        self,
        owner_id: str,
        kind: MediaKind,
        slot_id: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__("⋮⋮", parent)
        self.setObjectName("DragHandle")
        self.setToolTip("Drag to reorder track")
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._owner_id = owner_id
        self._kind = kind
        self._slot_id = slot_id
        self._press_pos: QPoint | None = None

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if not (event.buttons() & Qt.MouseButton.LeftButton) or self._press_pos is None:
            return
        if (event.position().toPoint() - self._press_pos).manhattanLength() < 6:
            return
        drag = QDrag(self)
        mime = QMimeData()
        raw_payload = f"{self._owner_id}|{self._kind.value}|{self._slot_id}".encode()
        mime.setData(_SLOT_MIME_TYPE, raw_payload)
        drag.setMimeData(mime)
        drag.exec(Qt.DropAction.MoveAction)
        self._press_pos = None


class _ClickableHeader(QFrame):
    """Card header bar toggling expand/collapse on left-click and context menu on right-click."""

    clicked = Signal()
    context_requested = Signal(object)  # QPoint (global)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("CardHeader")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self.context_requested.emit(event.globalPosition().toPoint())
            event.accept()
            return
        super().mousePressEvent(event)


class EmptyDropZone(QFrame):
    """Minimalist empty-state drop canvas shown before any videos are loaded."""

    paths_dropped = Signal(object)
    add_folder_clicked = Signal()
    add_files_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(10)
        layout.setContentsMargins(32, 48, 32, 48)

        title = QLabel("Drop a Movie, Season Folder, or Media Files")
        title.setStyleSheet("font-size: 15px; font-weight: 600;")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        sub = QLabel(
            "Works automatically for single movies, multiple movies, and multi-season TV series.\n"
            "Sidecar subtitles (.srt, .ass, .vtt, .idx/.sub) and dubs (.mka, .mp3, .aac) "
            "are matched automatically."
        )
        sub.setObjectName("SubtleSummary")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub.setWordWrap(True)
        layout.addWidget(sub)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.setAlignment(Qt.AlignmentFlag.AlignCenter)

        folder_btn = QPushButton("Open Folder...")
        folder_btn.clicked.connect(self.add_folder_clicked.emit)
        btn_row.addWidget(folder_btn)

        files_btn = QPushButton("Select Files...")
        files_btn.clicked.connect(self.add_files_clicked.emit)
        btn_row.addWidget(files_btn)

        layout.addSpacing(4)
        layout.addLayout(btn_row)

    def _set_drag_highlight(self, active: bool) -> None:
        if self.property("dragActive") != active:
            self.setProperty("dragActive", active)
            _refresh_widget_style(self)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if extract_local_paths(event.mimeData()):
            self._set_drag_highlight(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self._set_drag_highlight(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self._set_drag_highlight(False)
        paths = extract_local_paths(event.mimeData())
        if paths:
            self.paths_dropped.emit(paths)
            event.acceptProposedAction()
        else:
            event.ignore()


class MasterTrackRowWidget(QFrame):
    """Full-control track row used in Season Master Card and Movie/Single-Item cards."""

    toggled = Signal(str, bool)
    title_changed = Signal(str, str)
    lang_changed = Signal(str, str)
    move_up_clicked = Signal(str)
    move_down_clicked = Signal(str)
    remove_clicked = Signal(str)

    def __init__(
        self,
        slot: TrackSlot,
        index: int,
        total_count: int,
        description_text: str,
        is_default: bool,
        enabled: bool,
        title_text: str | None = None,
        lang_text: str | None = None,
        owner_id: str = "master",
        allow_remove: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.slot_id = slot.slot_id
        self.kind = slot.kind
        self._last_valid_title = slot.title if title_text is None else title_text
        self._last_valid_lang = slot.language if lang_text is None else lang_text
        self._lang_dirty = False
        self.setObjectName("TrackRow")
        self.setProperty("disabledTrack", not enabled)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 5, 6, 5)
        layout.setSpacing(6)

        handle = _DragHandleLabel(owner_id, slot.kind, slot.slot_id, self)
        layout.addWidget(handle)

        up_btn = QPushButton("▲")
        up_btn.setObjectName("IconBtn")
        up_btn.setToolTip("Move up")
        up_btn.setEnabled(index > 0)
        up_btn.clicked.connect(lambda: self.move_up_clicked.emit(self.slot_id))
        layout.addWidget(up_btn)

        down_btn = QPushButton("▼")
        down_btn.setObjectName("IconBtn")
        down_btn.setToolTip("Move down")
        down_btn.setEnabled(index < total_count - 1)
        down_btn.clicked.connect(lambda: self.move_down_clicked.emit(self.slot_id))
        layout.addWidget(down_btn)

        cb = QCheckBox()
        cb.setChecked(enabled)
        cb.setToolTip("Include this track in output MKV")
        cb.toggled.connect(lambda checked: self.toggled.emit(self.slot_id, checked))
        layout.addWidget(cb)

        kind_lbl = QLabel("AUDIO" if slot.kind == MediaKind.AUDIO else "SUB")
        kind_lbl.setObjectName("KindBadge")
        kind_lbl.setFixedWidth(48)
        kind_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(kind_lbl)

        badge = QLabel("Default" if is_default else f"#{index + 1}")
        badge.setObjectName("DefaultBadge" if is_default else "OrderBadge")
        badge.setFixedWidth(54)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(badge)

        desc = QLabel(description_text)
        desc.setObjectName("SubtleSummary" if enabled else "MutedText")
        desc.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        desc.setToolTip(description_text)
        layout.addWidget(desc, stretch=1)

        self.title_edit = QLineEdit(self._last_valid_title)
        self.title_edit.setPlaceholderText("Track title")
        self.title_edit.setToolTip("Display title in VLC / media players")
        self.title_edit.setFixedWidth(130)
        self.title_edit.textEdited.connect(self._on_title_edited)
        self.title_edit.editingFinished.connect(self._on_title_finished)
        layout.addWidget(self.title_edit)

        self.lang_edit = QLineEdit(self._last_valid_lang)
        self.lang_edit.setPlaceholderText("eng")
        self.lang_edit.setToolTip("ISO 639-2 language code (e.g. eng, fas, fra)")
        self.lang_edit.setMaxLength(8)
        self.lang_edit.setFixedWidth(48)
        self.lang_edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lang_edit.textEdited.connect(self._on_lang_edited)
        self.lang_edit.editingFinished.connect(self._on_lang_finished)
        layout.addWidget(self.lang_edit)

        if slot.origin == TrackOrigin.EXTERNAL and allow_remove:
            rm_btn = QPushButton("✕")
            rm_btn.setObjectName("IconBtn")
            rm_btn.setToolTip("Remove external track")
            rm_btn.clicked.connect(lambda: self.remove_clicked.emit(self.slot_id))
            layout.addWidget(rm_btn)
        else:
            spacer = QWidget()
            spacer.setFixedWidth(24)
            layout.addWidget(spacer)

    def _on_title_edited(self, text: str) -> None:
        cleaned = text.strip()
        if cleaned and cleaned != self._last_valid_title:
            self._last_valid_title = cleaned
            self.title_changed.emit(self.slot_id, cleaned)

    def _on_title_finished(self) -> None:
        cleaned = self.title_edit.text().strip()
        if not cleaned:
            self.title_edit.blockSignals(True)
            self.title_edit.setText(self._last_valid_title)
            self.title_edit.blockSignals(False)
            return
        if cleaned != self._last_valid_title:
            self._last_valid_title = cleaned
            self.title_changed.emit(self.slot_id, cleaned)

    def _on_lang_edited(self, _text: str) -> None:
        self._lang_dirty = True

    def _on_lang_finished(self) -> None:
        self._lang_dirty = False
        cleaned = self.lang_edit.text().strip()
        if not cleaned:
            self.lang_edit.blockSignals(True)
            self.lang_edit.setText(self._last_valid_lang)
            self.lang_edit.blockSignals(False)
            return
        self._last_valid_lang = cleaned
        self.lang_changed.emit(self.slot_id, cleaned)

    def flush_pending_edits(self) -> None:
        """Commit any unfocused in-progress edits before parent widgets rebuild."""
        self._on_title_finished()
        if self._lang_dirty:
            self._on_lang_finished()


class EpisodeTrackRowWidget(QFrame):
    """Per-episode track row inside an expanded episode accordion (overrides & attach/detach)."""

    toggled = Signal(str, bool)
    attach_clicked = Signal(str, object)  # (slot_id, MediaKind)
    detach_clicked = Signal(str)

    def __init__(
        self,
        cell: SlotMatchCell,
        is_default: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.slot_id = cell.slot_id
        self.setObjectName("TrackRow")
        self.setProperty("disabledTrack", not cell.item_enabled)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 5, 8, 5)
        layout.setSpacing(8)

        cb = QCheckBox()
        cb.setChecked(cell.item_enabled)
        cb.setToolTip("Toggle this track for this episode only")
        cb.toggled.connect(lambda checked: self.toggled.emit(self.slot_id, checked))
        layout.addWidget(cb)

        kind_lbl = QLabel("AUDIO" if cell.kind == MediaKind.AUDIO else "SUB")
        kind_lbl.setObjectName("KindBadge")
        kind_lbl.setFixedWidth(48)
        kind_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(kind_lbl)

        badge = QLabel("Default" if is_default else "")
        badge.setObjectName("DefaultBadge" if is_default else "OrderBadge")
        badge.setFixedWidth(54)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(badge)

        title_lbl = QLabel(f"{cell.slot_title} ({cell.language})")
        title_lbl.setObjectName("CardTitle" if cell.item_enabled else "MutedText")
        title_lbl.setMinimumWidth(140)
        layout.addWidget(title_lbl)

        if cell.is_override:
            ov = QLabel("override")
            ov.setObjectName("OverrideBadge")
            ov.setToolTip("Differs from Season Defaults")
            layout.addWidget(ov)

        detail_text, detail_status, detail_tip = self._describe_cell(cell)
        detail_lbl = QLabel(detail_text)
        detail_lbl.setProperty("status", detail_status)
        detail_lbl.setToolTip(detail_tip)
        detail_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout.addWidget(detail_lbl, stretch=1)

        if cell.origin == TrackOrigin.EXTERNAL:
            if cell.file_path is not None:
                detach_btn = QPushButton("✕")
                detach_btn.setObjectName("IconBtn")
                detach_btn.setToolTip("Detach this file from this episode")
                detach_btn.clicked.connect(lambda: self.detach_clicked.emit(self.slot_id))
                layout.addWidget(detach_btn)
            else:
                attach_btn = QPushButton("Attach...")
                attach_btn.setObjectName("GhostBtn")
                attach_btn.setToolTip("Choose a file for this track slot")
                attach_btn.clicked.connect(
                    lambda: self.attach_clicked.emit(self.slot_id, cell.kind)
                )
                layout.addWidget(attach_btn)

    @staticmethod
    def _describe_cell(cell: SlotMatchCell) -> tuple[str, str, str]:
        if cell.status == MatchStatus.DISABLED:
            return "Disabled for this episode", "muted", "Unchecked for this episode"
        if cell.origin == TrackOrigin.INTERNAL:
            if cell.status == MatchStatus.MISSING:
                return (
                    "Internal stream absent in this file",
                    "warn",
                    "This episode video lacks this stream index",
                )
            codec = f" ({cell.codec})" if cell.codec else ""
            return f"Embedded stream{codec}", "muted", cell.source_label or "Embedded stream"
        if cell.file_path is not None:
            return cell.file_path.name, "muted", str(cell.file_path)
        return (
            "Missing — drop file on this episode or click Attach",
            "warn",
            "No file matched for this episode",
        )


class SeasonMasterCard(QFrame):
    """Collapsible Season Defaults row at the top of the unified list (Series mode, 2+ episodes)."""

    expand_toggled = Signal(bool)
    add_track_folder_requested = Signal(object)  # MediaKind
    add_track_files_requested = Signal(object)  # MediaKind
    paths_dropped = Signal(object)
    slot_moved = Signal(object, str, str)  # (MediaKind, source_slot_id, target_slot_id)
    slot_toggled = Signal(str, bool)
    slot_title_changed = Signal(str, str)
    slot_lang_changed = Signal(str, str)
    slot_removed = Signal(str)

    def __init__(
        self,
        audio_slots: list[TrackSlot],
        subtitle_slots: list[TrackSlot],
        episode_count: int,
        expanded: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("MasterCard")
        self.setAcceptDrops(True)
        self._expanded = expanded
        self._rows_by_kind: dict[MediaKind, list[MasterTrackRowWidget]] = {
            MediaKind.AUDIO: [],
            MediaKind.SUBTITLE: [],
        }

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = _ClickableHeader(self)
        header.clicked.connect(self._toggle_expand)
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(12, 9, 10, 9)
        h_layout.setSpacing(8)

        chevron = QLabel("▾" if expanded else "▸")
        chevron.setObjectName("Chevron")
        chevron.setFixedWidth(14)
        h_layout.addWidget(chevron)

        title = QLabel("All Episodes (Season Defaults)")
        title.setObjectName("CardTitle")
        h_layout.addWidget(title)

        en_audio = sum(1 for s in audio_slots if s.enabled)
        en_sub = sum(1 for s in subtitle_slots if s.enabled)
        sub_plural = "s" if en_sub != 1 else ""
        summary = QLabel(
            f"{en_audio} Audio · {en_sub} Sub{sub_plural} · applies to all {episode_count} episodes"
        )
        summary.setObjectName("SubtleSummary")
        h_layout.addWidget(summary)
        h_layout.addStretch(1)

        add_btn = QPushButton("+ Add Track")
        add_btn.setObjectName("GhostBtn")
        add_menu = QMenu(add_btn)
        act_sub_folder = QAction("Subtitle Folder...", add_menu)
        act_sub_folder.triggered.connect(
            lambda: self.add_track_folder_requested.emit(MediaKind.SUBTITLE)
        )
        add_menu.addAction(act_sub_folder)

        act_sub_files = QAction("Subtitle Files...", add_menu)
        act_sub_files.triggered.connect(
            lambda: self.add_track_files_requested.emit(MediaKind.SUBTITLE)
        )
        add_menu.addAction(act_sub_files)

        add_menu.addSeparator()

        act_aud_folder = QAction("Audio / Dub Folder...", add_menu)
        act_aud_folder.triggered.connect(
            lambda: self.add_track_folder_requested.emit(MediaKind.AUDIO)
        )
        add_menu.addAction(act_aud_folder)

        act_aud_files = QAction("Audio / Dub Files...", add_menu)
        act_aud_files.triggered.connect(
            lambda: self.add_track_files_requested.emit(MediaKind.AUDIO)
        )
        add_menu.addAction(act_aud_files)

        add_btn.setMenu(add_menu)
        h_layout.addWidget(add_btn)

        root.addWidget(header)

        if expanded:
            divider = QFrame()
            divider.setObjectName("HDivider")
            root.addWidget(divider)

            body = QWidget()
            b_layout = QVBoxLayout(body)
            b_layout.setContentsMargins(12, 8, 12, 10)
            b_layout.setSpacing(5)

            self._populate_group(
                b_layout, MediaKind.AUDIO, "AUDIO TRACKS", audio_slots, episode_count
            )
            self._populate_group(
                b_layout, MediaKind.SUBTITLE, "SUBTITLE TRACKS", subtitle_slots, episode_count
            )

            hint = QLabel(
                "Drag ⋮⋮ or use ▲/▼ to reorder · "
                "First checked Audio & Subtitle become Default in VLC"
            )
            hint.setObjectName("MutedText")
            b_layout.addSpacing(2)
            b_layout.addWidget(hint)
            root.addWidget(body)

    def _populate_group(
        self,
        layout: QVBoxLayout,
        kind: MediaKind,
        heading: str,
        slots: list[TrackSlot],
        episode_count: int,
    ) -> None:
        lbl = QLabel(heading)
        lbl.setObjectName("GroupMicroLabel")
        layout.addWidget(lbl)

        if not slots:
            empty = QLabel(f"No {kind.value} tracks loaded.")
            empty.setObjectName("MutedText")
            layout.addWidget(empty)
            return

        first_enabled_id = next(
            (
                s.slot_id
                for s in slots
                if s.enabled and (s.origin == TrackOrigin.INTERNAL or bool(s.episode_files))
            ),
            None,
        )
        if first_enabled_id is None:
            first_enabled_id = next((s.slot_id for s in slots if s.enabled), None)

        total = len(slots)
        for idx, slot in enumerate(slots):
            row = MasterTrackRowWidget(
                slot=slot,
                index=idx,
                total_count=total,
                description_text=slot.description(total_episodes=episode_count),
                is_default=(slot.slot_id == first_enabled_id),
                enabled=slot.enabled,
                allow_remove=True,
                parent=self,
            )
            row.toggled.connect(self.slot_toggled.emit)
            row.title_changed.connect(self.slot_title_changed.emit)
            row.lang_changed.connect(self.slot_lang_changed.emit)
            row.move_up_clicked.connect(lambda sid, k=kind: self._emit_step_move(k, sid, -1))
            row.move_down_clicked.connect(lambda sid, k=kind: self._emit_step_move(k, sid, +1))
            row.remove_clicked.connect(self.slot_removed.emit)
            layout.addWidget(row)
            self._rows_by_kind[kind].append(row)

    def flush_pending_edits(self) -> None:
        for rows in self._rows_by_kind.values():
            for row in rows:
                row.flush_pending_edits()

    def update_slot_lang_field(self, slot_id: str, normalized_lang: str) -> None:
        for rows in self._rows_by_kind.values():
            for row in rows:
                if row.slot_id == slot_id:
                    row._last_valid_lang = normalized_lang
                    if row.lang_edit.text() != normalized_lang:
                        row.lang_edit.blockSignals(True)
                        row.lang_edit.setText(normalized_lang)
                        row.lang_edit.blockSignals(False)
                    return

    def _toggle_expand(self) -> None:
        self.expand_toggled.emit(not self._expanded)

    def _emit_step_move(self, kind: MediaKind, slot_id: str, delta: int) -> None:
        rows = self._rows_by_kind[kind]
        ids = [r.slot_id for r in rows]
        if slot_id not in ids:
            return
        idx = ids.index(slot_id)
        target_idx = idx + delta
        if 0 <= target_idx < len(ids):
            self.slot_moved.emit(kind, slot_id, ids[target_idx])

    def _set_drag_highlight(self, active: bool) -> None:
        if self.property("dragActive") != active:
            self.setProperty("dragActive", active)
            _refresh_widget_style(self)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        mime = event.mimeData()
        if _parse_slot_drag(mime, "master") is not None or extract_local_paths(mime):
            self._set_drag_highlight(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        mime = event.mimeData()
        if _parse_slot_drag(mime, "master") is not None or mime.hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self._set_drag_highlight(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self._set_drag_highlight(False)
        mime = event.mimeData()
        parsed = _parse_slot_drag(mime, "master")
        if parsed is not None:
            kind, source_id = parsed
            target_id = self._find_drop_target_slot_id(kind, event.position().toPoint())
            if target_id and target_id != source_id:
                self.slot_moved.emit(kind, source_id, target_id)
            event.acceptProposedAction()
            return

        paths = extract_local_paths(mime)
        if paths:
            self.paths_dropped.emit(paths)
            event.acceptProposedAction()
            return

        event.ignore()

    def _find_drop_target_slot_id(self, kind: MediaKind, pos_in_card: QPoint) -> str | None:
        rows = self._rows_by_kind.get(kind, [])
        if not rows:
            return None
        global_y = self.mapToGlobal(pos_in_card).y()
        for row in rows:
            row_mid_y = row.mapToGlobal(QPoint(0, row.height() // 2)).y()
            if global_y < row_mid_y:
                return row.slot_id
        return rows[-1].slot_id


class MediaItemCard(QFrame):
    """Collapsible accordion card for a single Movie or TV Series Episode."""

    expand_toggled = Signal(int, bool)
    paths_dropped = Signal(object)
    files_dropped_on_item = Signal(int, object)
    # (item_key, MediaKind | None, slot_id | None)
    attach_dialog_requested = Signal(int, object, object)
    detach_requested = Signal(int, str)
    item_slot_toggled = Signal(int, str, bool)
    # (item_key, MediaKind, source_slot_id, target_slot_id)
    item_slot_moved = Signal(int, object, str, str)
    item_slot_title_changed = Signal(int, str, str)
    item_slot_lang_changed = Signal(int, str, str)
    rename_requested = Signal(int)
    renumber_requested = Signal(int)
    remove_requested = Signal(int)

    def __init__(
        self,
        row: EpisodeMatchRow,
        slots_by_id: dict[str, TrackSlot],
        expanded: bool,
        inline_full_controls: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.item_key = row.item_key
        self.episode_num = row.item_key
        self._row = row
        self._expanded = expanded
        self._inline_full_controls = inline_full_controls
        self._rows_by_kind: dict[MediaKind, list[MasterTrackRowWidget]] = {
            MediaKind.AUDIO: [],
            MediaKind.SUBTITLE: [],
        }

        self.setObjectName("ItemCard")
        self.setAcceptDrops(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = _ClickableHeader(self)
        header.clicked.connect(
            lambda: self.expand_toggled.emit(self.item_key, not self._expanded)
        )
        header.context_requested.connect(self._open_context_menu)

        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(12, 8, 8, 8)
        h_layout.setSpacing(8)

        chevron = QLabel("▾" if expanded else "▸")
        chevron.setObjectName("Chevron")
        chevron.setFixedWidth(14)
        h_layout.addWidget(chevron)

        badge = QLabel(row.display_badge or f"E{row.episode_num:02d}")
        badge.setObjectName("ItemBadge")
        h_layout.addWidget(badge)

        out_lbl = QLabel(row.output_filename)
        out_lbl.setObjectName("CardTitle")
        out_lbl.setToolTip(f"Output: {row.output_filename}\nSource: {row.video_path}")
        h_layout.addWidget(out_lbl)

        if row.video_path.name != row.output_filename:
            src_lbl = QLabel(f"← {row.video_path.name}")
            src_lbl.setObjectName("MutedText")
            src_lbl.setToolTip(str(row.video_path))
            src_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            h_layout.addWidget(src_lbl, stretch=1)
        else:
            h_layout.addStretch(1)

        counts_text, status_text, status_kind, tooltip = self._summarize_row(row)
        counts_lbl = QLabel(counts_text)
        counts_lbl.setObjectName("SubtleSummary")
        counts_lbl.setToolTip(tooltip)
        h_layout.addWidget(counts_lbl)

        status_lbl = QLabel(status_text)
        status_lbl.setProperty("status", status_kind)
        status_lbl.setToolTip(tooltip)
        h_layout.addWidget(status_lbl)

        menu_btn = QPushButton("⋯")
        menu_btn.setObjectName("IconBtn")
        menu_btn.setToolTip("Item actions")
        menu_btn.clicked.connect(
            lambda: self._open_context_menu(menu_btn.mapToGlobal(QPoint(0, menu_btn.height())))
        )
        h_layout.addWidget(menu_btn)

        root.addWidget(header)

        if expanded:
            divider = QFrame()
            divider.setObjectName("HDivider")
            root.addWidget(divider)

            body = QWidget()
            b_layout = QVBoxLayout(body)
            b_layout.setContentsMargins(14, 8, 12, 10)
            b_layout.setSpacing(5)

            if inline_full_controls:
                self._build_full_inline_tracks(b_layout, row, slots_by_id)
            else:
                self._build_episode_override_tracks(b_layout, row)

            footer = QHBoxLayout()
            footer.setContentsMargins(0, 4, 0, 0)
            footer.setSpacing(8)
            tip = QLabel("Drop .srt, .ass, or .mka directly onto this card to attach")
            tip.setObjectName("MutedText")
            footer.addWidget(tip)
            footer.addStretch(1)

            attach_btn = QPushButton("+ Attach Track...")
            attach_btn.setObjectName("GhostBtn")
            attach_btn.clicked.connect(
                lambda: self.attach_dialog_requested.emit(self.item_key, None, None)
            )
            footer.addWidget(attach_btn)
            b_layout.addLayout(footer)

            root.addWidget(body)

    def _build_full_inline_tracks(
        self,
        layout: QVBoxLayout,
        row: EpisodeMatchRow,
        slots_by_id: dict[str, TrackSlot],
    ) -> None:
        """Independent reorder/title/lang controls inside the card (Movie or 1-episode mode)."""
        for kind, heading, cells in (
            (MediaKind.AUDIO, "AUDIO", row.audio_cells),
            (MediaKind.SUBTITLE, "SUBTITLES", row.subtitle_cells),
        ):
            lbl = QLabel(heading)
            lbl.setObjectName("GroupMicroLabel")
            layout.addWidget(lbl)

            if not cells:
                empty = QLabel(f"No {kind.value} tracks attached.")
                empty.setObjectName("MutedText")
                layout.addWidget(empty)
                continue

            first_active_id = next(
                (c.slot_id for c in cells if c.status == MatchStatus.MATCHED), None
            )
            total = len(cells)
            for idx, cell in enumerate(cells):
                slot = slots_by_id.get(cell.slot_id)
                if slot is None:
                    continue
                if cell.origin == TrackOrigin.EXTERNAL and cell.file_path is not None:
                    desc = f"External · {cell.file_path.name}"
                else:
                    desc = cell.source_label or slot.description(total_episodes=1)

                track_row = MasterTrackRowWidget(
                    slot=slot,
                    index=idx,
                    total_count=total,
                    description_text=desc,
                    is_default=(cell.slot_id == first_active_id),
                    enabled=cell.item_enabled,
                    title_text=cell.slot_title,
                    lang_text=cell.language,
                    owner_id=f"item_{self.item_key}",
                    allow_remove=(cell.origin == TrackOrigin.EXTERNAL),
                    parent=self,
                )
                track_row.toggled.connect(
                    lambda sid, checked: self.item_slot_toggled.emit(self.item_key, sid, checked)
                )
                track_row.title_changed.connect(
                    lambda sid, text: self.item_slot_title_changed.emit(self.item_key, sid, text)
                )
                track_row.lang_changed.connect(
                    lambda sid, text: self.item_slot_lang_changed.emit(self.item_key, sid, text)
                )
                track_row.move_up_clicked.connect(
                    lambda sid, k=kind: self._emit_step_move(k, sid, -1)
                )
                track_row.move_down_clicked.connect(
                    lambda sid, k=kind: self._emit_step_move(k, sid, +1)
                )
                track_row.remove_clicked.connect(
                    lambda sid: self.detach_requested.emit(self.item_key, sid)
                )
                layout.addWidget(track_row)
                self._rows_by_kind[kind].append(track_row)

    def _build_episode_override_tracks(self, layout: QVBoxLayout, row: EpisodeMatchRow) -> None:
        """Per-episode inspection, override toggle, and attach/detach rows (Series mode)."""
        all_groups = (
            (MediaKind.AUDIO, "AUDIO", row.audio_cells),
            (MediaKind.SUBTITLE, "SUBTITLES", row.subtitle_cells),
        )
        for kind, heading, cells in all_groups:
            lbl = QLabel(heading)
            lbl.setObjectName("GroupMicroLabel")
            layout.addWidget(lbl)

            if not cells:
                empty = QLabel(f"No {kind.value} tracks.")
                empty.setObjectName("MutedText")
                layout.addWidget(empty)
                continue

            first_active_id = next(
                (c.slot_id for c in cells if c.status == MatchStatus.MATCHED), None
            )
            for cell in cells:
                ep_row = EpisodeTrackRowWidget(
                    cell=cell,
                    is_default=(cell.slot_id == first_active_id),
                    parent=self,
                )
                ep_row.toggled.connect(
                    lambda sid, checked: self.item_slot_toggled.emit(self.item_key, sid, checked)
                )
                ep_row.attach_clicked.connect(
                    lambda sid, k: self.attach_dialog_requested.emit(self.item_key, k, sid)
                )
                ep_row.detach_clicked.connect(
                    lambda sid: self.detach_requested.emit(self.item_key, sid)
                )
                layout.addWidget(ep_row)

    def flush_pending_edits(self) -> None:
        for rows in self._rows_by_kind.values():
            for row in rows:
                row.flush_pending_edits()

    def update_slot_lang_field(self, slot_id: str, normalized_lang: str) -> None:
        for rows in self._rows_by_kind.values():
            for row in rows:
                if row.slot_id == slot_id:
                    row._last_valid_lang = normalized_lang
                    if row.lang_edit.text() != normalized_lang:
                        row.lang_edit.blockSignals(True)
                        row.lang_edit.setText(normalized_lang)
                        row.lang_edit.blockSignals(False)
                    return

    @staticmethod
    def _summarize_row(row: EpisodeMatchRow) -> tuple[str, str, str, str]:
        active_audio = [c for c in row.audio_cells if c.status == MatchStatus.MATCHED]
        active_subs = [c for c in row.subtitle_cells if c.status == MatchStatus.MATCHED]
        missing = [
            c for c in (*row.audio_cells, *row.subtitle_cells) if c.status == MatchStatus.MISSING
        ]
        sub_plural = "s" if len(active_subs) != 1 else ""
        counts = f"{len(active_audio)} Audio · {len(active_subs)} Sub{sub_plural}"

        tip_lines = []
        for c in (*row.audio_cells, *row.subtitle_cells):
            if c.status == MatchStatus.DISABLED:
                continue
            mark = "✓" if c.status == MatchStatus.MATCHED else "!"
            extra = f" ({c.file_path.name})" if c.file_path else ""
            tip_lines.append(f"{mark} [{c.kind.value.upper()}] {c.slot_title}{extra}")
        tooltip = "\n".join(tip_lines) if tip_lines else "Video stream only"

        if missing:
            names = ", ".join(c.slot_title for c in missing[:2])
            more = f" +{len(missing) - 2}" if len(missing) > 2 else ""
            return counts, f"Missing: {names}{more}", "warn", tooltip
        if not active_audio and not active_subs:
            return "Video only", "Ready", "muted", tooltip
        return counts, "Ready", "ok", tooltip

    def _open_context_menu(self, global_pos: QPoint) -> None:
        menu = QMenu(self)

        act_sub = QAction("Attach Subtitle File...", menu)
        act_sub.triggered.connect(
            lambda: self.attach_dialog_requested.emit(self.item_key, MediaKind.SUBTITLE, None)
        )
        menu.addAction(act_sub)

        act_audio = QAction("Attach Audio / Dub File...", menu)
        act_audio.triggered.connect(
            lambda: self.attach_dialog_requested.emit(self.item_key, MediaKind.AUDIO, None)
        )
        menu.addAction(act_audio)

        menu.addSeparator()

        act_rename = QAction("Rename Output File...", menu)
        act_rename.triggered.connect(lambda: self.rename_requested.emit(self.item_key))
        menu.addAction(act_rename)

        renum_label = (
            "Assign Episode Number..."
            if self._row.is_standalone
            else f"Renumber Episode ({self._row.display_badge})..."
        )
        act_renum = QAction(renum_label, menu)
        act_renum.triggered.connect(lambda: self.renumber_requested.emit(self.item_key))
        menu.addAction(act_renum)

        menu.addSeparator()

        act_remove = QAction("Remove", menu)
        act_remove.triggered.connect(lambda: self.remove_requested.emit(self.item_key))
        menu.addAction(act_remove)

        menu.exec(global_pos)

    def _emit_step_move(self, kind: MediaKind, slot_id: str, delta: int) -> None:
        rows = self._rows_by_kind[kind]
        ids = [r.slot_id for r in rows]
        if slot_id not in ids:
            return
        idx = ids.index(slot_id)
        target_idx = idx + delta
        if 0 <= target_idx < len(ids):
            self.item_slot_moved.emit(self.item_key, kind, slot_id, ids[target_idx])

    def _set_drag_highlight(self, active: bool) -> None:
        if self.property("dragActive") != active:
            self.setProperty("dragActive", active)
            _refresh_widget_style(self)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        mime = event.mimeData()
        owner_id = f"item_{self.item_key}"
        if self._inline_full_controls and _parse_slot_drag(mime, owner_id) is not None:
            self._set_drag_highlight(True)
            event.acceptProposedAction()
            return
        if extract_local_paths(mime):
            self._set_drag_highlight(True)
            event.acceptProposedAction()
            return
        event.ignore()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        mime = event.mimeData()
        owner_id = f"item_{self.item_key}"
        has_own_slot = (
            self._inline_full_controls and _parse_slot_drag(mime, owner_id) is not None
        )
        if has_own_slot or mime.hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self._set_drag_highlight(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self._set_drag_highlight(False)
        mime = event.mimeData()
        owner_id = f"item_{self.item_key}"
        parsed = _parse_slot_drag(mime, owner_id) if self._inline_full_controls else None
        if parsed is not None:
            kind, source_id = parsed
            target_id = self._find_drop_target_slot_id(kind, event.position().toPoint())
            if target_id and target_id != source_id:
                self.item_slot_moved.emit(self.item_key, kind, source_id, target_id)
            event.acceptProposedAction()
            return

        paths = extract_local_paths(mime)
        if not paths:
            event.ignore()
            return

        if is_direct_track_drop(paths):
            self.files_dropped_on_item.emit(self.item_key, paths)
        else:
            self.paths_dropped.emit(paths)
        event.acceptProposedAction()

    def _find_drop_target_slot_id(self, kind: MediaKind, pos_in_card: QPoint) -> str | None:
        rows = self._rows_by_kind.get(kind, [])
        if not rows:
            return None
        global_y = self.mapToGlobal(pos_in_card).y()
        for row in rows:
            row_mid_y = row.mapToGlobal(QPoint(0, row.height() // 2)).y()
            if global_y < row_mid_y:
                return row.slot_id
        return rows[-1].slot_id
