"""Core data models for SeriesMux (GUI-independent, supports movies and TV series)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class MediaKind(str, Enum):
    """Supported media asset categories."""

    VIDEO = "video"
    AUDIO = "audio"
    SUBTITLE = "subtitle"


class ProjectMode(str, Enum):
    """Detected project mode based on loaded video items."""

    EMPTY = "empty"
    MOVIE = "movie"
    SERIES = "series"


class TrackOrigin(str, Enum):
    """Whether a track originates inside the video file or from external files."""

    INTERNAL = "internal"
    EXTERNAL = "external"


class MatchStatus(str, Enum):
    """Per-item match state for a single track slot in the preview matrix."""

    MATCHED = "matched"
    MISSING = "missing"
    DISABLED = "disabled"


@dataclass(frozen=True)
class InternalStreamInfo:
    """Metadata for a single embedded audio or subtitle stream probed via ffprobe."""

    kind: MediaKind
    stream_index: int
    global_index: int
    codec: str
    language: str = "und"
    title: str = ""
    forced: bool = False
    hearing_impaired: bool = False
    comment: bool = False

    def format_summary(self) -> str:
        """Return a concise human-readable description for UI display."""
        label = "Audio" if self.kind == MediaKind.AUDIO else "Sub"
        title_part = f" '{self.title}'" if self.title else ""
        flags: list[str] = []
        if self.forced:
            flags.append("Forced")
        if self.hearing_impaired:
            flags.append("SDH")
        if self.comment:
            flags.append("Commentary")
        flag_part = f" [{'/'.join(flags)}]" if flags else ""
        idx = self.stream_index + 1
        return f"Internal {label} #{idx} · {self.language} ({self.codec}){title_part}{flag_part}"


@dataclass
class TrackSlot:
    """Represents one ordered audio or subtitle slot across the batch.

    Internal slots reference an embedded stream index (`internal_stream_index`).
    External slots map item keys directly to file paths (`episode_files`),
    enabling multi-season series matching, standalone movie matching, and overrides.
    """

    slot_id: str
    kind: MediaKind
    origin: TrackOrigin
    title: str
    language: str = "und"
    enabled: bool = True
    internal_stream_index: int | None = None
    codec: str = ""
    source_label: str = ""
    episode_files: dict[int, Path] = field(default_factory=dict)
    unmatched_files: list[Path] = field(default_factory=list)

    def description(self, total_episodes: int = 0) -> str:
        """Return a dynamic status string describing this track source."""
        if self.origin == TrackOrigin.INTERNAL:
            if self.source_label:
                return self.source_label
            idx = (self.internal_stream_index or 0) + 1
            kind_name = "Audio" if self.kind == MediaKind.AUDIO else "Sub"
            codec_part = f" ({self.codec})" if self.codec else ""
            return f"Internal {kind_name} #{idx}{codec_part}"

        matched = len(self.episode_files)
        label_prefix = f"External ({self.source_label})" if self.source_label else "External"
        if total_episodes > 1:
            return f"{label_prefix} · {matched}/{total_episodes} matched"
        if matched == 1:
            only_file = next(iter(self.episode_files.values()))
            return f"External · {only_file.name}"
        return f"{label_prefix} · {matched} file(s)"


@dataclass
class EpisodeItem:
    """Represents a single video item (TV series episode or standalone movie) and its overrides."""

    episode_num: int
    video_path: Path
    internal_audios: list[InternalStreamInfo] = field(default_factory=list)
    internal_subs: list[InternalStreamInfo] = field(default_factory=list)
    probed: bool = False
    is_standalone: bool = False
    custom_stem: str | None = None
    disabled_slot_ids: set[str] = field(default_factory=set)
    enabled_slot_ids: set[str] = field(default_factory=set)
    audio_order: list[str] | None = None
    subtitle_order: list[str] | None = None
    title_overrides: dict[str, str] = field(default_factory=dict)
    lang_overrides: dict[str, str] = field(default_factory=dict)
    season_num: int | None = None
    item_key: int = 0
    duration_seconds: float = 0.0
    has_attachments: bool = False

    def __post_init__(self) -> None:
        if self.item_key == 0:
            self.item_key = self.episode_num

    def has_internal_stream(self, kind: MediaKind, stream_index: int) -> bool:
        """Check whether this video contains the given internal stream index."""
        streams = self.internal_audios if kind == MediaKind.AUDIO else self.internal_subs
        return 0 <= stream_index < len(streams)

    def get_internal_stream(
        self, kind: MediaKind, stream_index: int
    ) -> InternalStreamInfo | None:
        """Return the internal stream info at `stream_index`, if present."""
        streams = self.internal_audios if kind == MediaKind.AUDIO else self.internal_subs
        if 0 <= stream_index < len(streams):
            return streams[stream_index]
        return None

    def is_slot_enabled(self, slot: TrackSlot) -> bool:
        """Return effective enabled state for `slot` on this item, respecting overrides."""
        if slot.slot_id in self.disabled_slot_ids:
            return False
        if slot.slot_id in self.enabled_slot_ids:
            return True
        return slot.enabled

    def has_slot_override(self, slot: TrackSlot) -> bool:
        """Return True if this item overrides the global enabled flag of `slot`."""
        return (slot.slot_id in self.disabled_slot_ids and slot.enabled) or (
            slot.slot_id in self.enabled_slot_ids and not slot.enabled
        )

    def ordered_slots(self, kind: MediaKind, global_slots: list[TrackSlot]) -> list[TrackSlot]:
        """Return `global_slots` ordered according to this item's independent order if set."""
        custom = self.audio_order if kind == MediaKind.AUDIO else self.subtitle_order
        if not custom:
            return list(global_slots)
        by_id = {s.slot_id: s for s in global_slots}
        ordered = [by_id[sid] for sid in custom if sid in by_id]
        seen = {s.slot_id for s in ordered}
        ordered.extend(s for s in global_slots if s.slot_id not in seen)
        return ordered

    def effective_slot_title(self, slot: TrackSlot) -> str:
        """Return this item's custom title override for `slot`, or the slot's default title."""
        return self.title_overrides.get(slot.slot_id, slot.title)

    def effective_slot_language(self, slot: TrackSlot) -> str:
        """Return this item's custom language override for `slot`, or the slot's default."""
        return self.lang_overrides.get(slot.slot_id, slot.language)


# Semantic alias for callers referring to both movies and episodes
MediaItem = EpisodeItem


@dataclass(frozen=True)
class SlotMatchCell:
    """Status of one track slot for one video item in the preview matrix."""

    slot_id: str
    slot_title: str
    kind: MediaKind
    origin: TrackOrigin
    status: MatchStatus
    file_path: Path | None = None
    language: str = "und"
    codec: str = ""
    source_label: str = ""
    item_enabled: bool = True
    is_override: bool = False


@dataclass(frozen=True)
class EpisodeMatchRow:
    """Preview row summarizing a movie or episode and all relevant track slot matches."""

    episode_num: int
    video_path: Path
    output_filename: str
    audio_cells: list[SlotMatchCell]
    subtitle_cells: list[SlotMatchCell]
    is_standalone: bool = False
    display_badge: str = ""
    custom_stem: str | None = None
    season_num: int | None = None
    item_key: int = 0

    def __post_init__(self) -> None:
        if self.item_key == 0:
            object.__setattr__(self, "item_key", self.episode_num)

    @property
    def has_missing_tracks(self) -> bool:
        """Return True if any enabled slot is missing a source for this item."""
        return any(
            cell.status == MatchStatus.MISSING
            for cell in (*self.audio_cells, *self.subtitle_cells)
        )


@dataclass
class AddPathsReport:
    """Summary returned after adding files or folders to a SeriesProject."""

    added_episodes: list[int] = field(default_factory=list)
    added_movies: list[int] = field(default_factory=list)
    replaced_episodes: list[int] = field(default_factory=list)
    unmatched_videos: list[Path] = field(default_factory=list)
    created_slots: list[str] = field(default_factory=list)
    matched_external_count: int = 0
    unmatched_external_files: list[Path] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class MuxConfig:
    """Immutable snapshot of settings passed to the batch muxer."""

    series_name: str
    season_num: int
    output_dir: Path
    audio_slots: list[TrackSlot]
    subtitle_slots: list[TrackSlot]
    strip_global_metadata: bool = True
    output_extension: str = ".mkv"
    strip_chapters: bool = False


@dataclass
class EpisodeMuxResult:
    """Outcome of muxing a single video item."""

    episode_num: int
    output_path: Path | None
    success: bool
    error_message: str = ""
    warnings: list[str] = field(default_factory=list)
    cancelled: bool = False
    item_key: int = 0

    def __post_init__(self) -> None:
        if self.item_key == 0:
            self.item_key = self.episode_num


@dataclass
class BatchMuxReport:
    """Aggregated outcome of a batch mux run."""

    results: list[EpisodeMuxResult] = field(default_factory=list)
    cancelled: bool = False

    @property
    def total_count(self) -> int:
        return len(self.results)

    @property
    def succeeded_count(self) -> int:
        return sum(1 for r in self.results if r.success)

    @property
    def failed_count(self) -> int:
        return sum(1 for r in self.results if not r.success and not r.cancelled)
