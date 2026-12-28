"""SeriesMux: Cross-platform batch MKV muxer and metadata cleaner for TV series."""

from .media import (
    MediaProbeError,
    check_required_binaries,
    find_binary,
    get_base_dir,
    probe_media_streams,
)
from .models import (
    AddPathsReport,
    BatchMuxReport,
    EpisodeItem,
    EpisodeMatchRow,
    EpisodeMuxResult,
    InternalStreamInfo,
    MatchStatus,
    MediaKind,
    MuxConfig,
    SlotMatchCell,
    TrackOrigin,
    TrackSlot,
)
from .muxer import BatchMuxRunner, build_ffmpeg_command, resolve_slot_language
from .parser import (
    AUDIO_EXTENSIONS,
    SUBTITLE_EXTENSIONS,
    VIDEO_EXTENSIONS,
    classify_media_path,
    extract_episode_num,
    extract_season_num,
    format_episode_stem,
    guess_series_and_season,
    sanitize_series_name,
)
from .project import SeriesProject
from .subtitle import (
    convert_subtitle_to_utf8,
    decode_subtitle_bytes,
    detect_subtitle_language,
    guess_language_from_hint,
    normalize_lang_code,
)

__version__ = "0.1.0"

__all__ = [
    "AUDIO_EXTENSIONS",
    "AddPathsReport",
    "BatchMuxReport",
    "BatchMuxRunner",
    "EpisodeItem",
    "EpisodeMatchRow",
    "EpisodeMuxResult",
    "InternalStreamInfo",
    "MatchStatus",
    "MediaKind",
    "MediaProbeError",
    "MuxConfig",
    "SUBTITLE_EXTENSIONS",
    "SeriesProject",
    "SlotMatchCell",
    "TrackOrigin",
    "TrackSlot",
    "VIDEO_EXTENSIONS",
    "__version__",
    "build_ffmpeg_command",
    "check_required_binaries",
    "classify_media_path",
    "convert_subtitle_to_utf8",
    "decode_subtitle_bytes",
    "detect_subtitle_language",
    "extract_episode_num",
    "extract_season_num",
    "find_binary",
    "format_episode_stem",
    "get_base_dir",
    "guess_language_from_hint",
    "guess_series_and_season",
    "normalize_lang_code",
    "probe_media_streams",
    "resolve_slot_language",
    "sanitize_series_name",
]
