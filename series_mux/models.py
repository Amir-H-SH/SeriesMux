"""Core data models for SeriesMux (GUI-independent)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class MediaKind(str, Enum):
    """Supported media asset categories."""

    VIDEO = "video"
    AUDIO = "audio"
    SUBTITLE = "subtitle"


class TrackOrigin(str, Enum):
    """Whether a track originates inside the video file or from external files."""

    INTERNAL = "internal"
    EXTERNAL = "external"


class MatchStatus(str, Enum):
    """Per-episode match state for a single track slot in the preview matrix."""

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

    def format_summary(self) -> str:
        """Return a concise human-readable description for UI display."""
        label = "Audio" if self.kind == MediaKind.AUDIO else "Sub"
        title_part = f" '{self.title}'" if self.title else ""
        return f"[Internal] {label} #{self.stream_index + 1} | {self.language} ({self.codec}){title_part}"


@dataclass
class TrackSlot:
    """Represents one ordered audio or subtitle slot across the batch.

    Internal slots reference an embedded stream index (`internal_stream_index`).
    External slots map episode numbers directly to file paths (`episode_files`),
    enabling both batch folder matching and per-episode drag-and-drop overrides.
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
            return f"[Internal] {kind_name} #{idx}{codec_part}"

        matched = len(self.episode_files)
        label_prefix = f"[External: {self.source_label}]" if self.source_label else "[External]"
        if total_episodes > 0:
            return f"{label_prefix} {matched}/{total_episodes} episodes matched"
        return f"{label_prefix} {matched} file(s) loaded"


@dataclass
class EpisodeItem:
    """Represents a single TV series episode video file and its probed streams."""

    episode_num: int
    video_path: Path
    internal_audios: list[InternalStreamInfo] = field(default_factory=list)
    internal_subs: list[InternalStreamInfo] = field(default_factory=list)
    probed: bool = False

    def has_internal_stream(self, kind: MediaKind, stream_index: int) -> bool:
        """Check whether this episode contains the given internal stream index."""
        streams = self.internal_audios if kind == MediaKind.AUDIO else self.internal_subs
        return 0 <= stream_index < len(streams)

    def get_internal_stream(self, kind: MediaKind, stream_index: int) -> InternalStreamInfo | None:
        """Return the internal stream info at `stream_index`, if present."""
        streams = self.internal_audios if kind == MediaKind.AUDIO else self.internal_subs
        if 0 <= stream_index < len(streams):
            return streams[stream_index]
        return None


@dataclass(frozen=True)
class SlotMatchCell:
    """Status of one track slot for one episode in the preview table."""

    slot_id: str
    slot_title: str
    kind: MediaKind
    origin: TrackOrigin
    status: MatchStatus
    file_path: Path | None = None


@dataclass(frozen=True)
class EpisodeMatchRow:
    """Preview row summarizing an episode and all active track slot matches."""

    episode_num: int
    video_path: Path
    output_filename: str
    audio_cells: list[SlotMatchCell]
    subtitle_cells: list[SlotMatchCell]

    @property
    def has_missing_tracks(self) -> bool:
        """Return True if any enabled slot is missing a source for this episode."""
        return any(
            cell.status == MatchStatus.MISSING
            for cell in (*self.audio_cells, *self.subtitle_cells)
        )


@dataclass
class AddPathsReport:
    """Summary returned after adding files or folders to a SeriesProject."""

    added_episodes: list[int] = field(default_factory=list)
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


@dataclass
class EpisodeMuxResult:
    """Outcome of muxing a single episode."""

    episode_num: int
    output_path: Path | None
    success: bool
    error_message: str = ""
    warnings: list[str] = field(default_factory=list)
    cancelled: bool = False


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
