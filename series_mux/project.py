"""Dynamic project state manager supporting movies, multi-season series, and track overrides."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Callable, Iterable
from copy import deepcopy
from pathlib import Path
from typing import Any

from .media import MediaProbeError, MediaProbeInfo, probe_media_info
from .models import (
    AddPathsReport,
    EpisodeItem,
    EpisodeMatchRow,
    InternalStreamInfo,
    MatchStatus,
    MediaKind,
    MuxConfig,
    ProjectMode,
    SlotMatchCell,
    TrackOrigin,
    TrackSlot,
)
from .parser import (
    classify_media_path,
    compute_name_similarity,
    extract_episode_num,
    extract_season_num,
    format_episode_stem,
    format_movie_stem,
    guess_series_and_season,
    has_strong_episode_marker,
    sanitize_output_stem,
    sanitize_series_name,
)
from .subtitle import (
    ISO_TO_LABEL,
    detect_subtitle_language,
    guess_language_from_hint,
    is_binary_subtitle,
    normalize_lang_code,
    resolve_vobsub_index,
)

ProberFn = Callable[[Path], Any]

_SIDECAR_DIR_TOKENS: frozenset[str] = frozenset(
    {
        "sub",
        "subs",
        "subtitle",
        "subtitles",
        "srt",
        "ass",
        "ssa",
        "vtt",
        "en_subs",
        "fa_subs",
        "dub",
        "dubs",
        "dubbed",
        "dub_audio",
        "farsidub",
        "persiandub",
        "audio",
        "audios",
        "sound",
    }
)
_PERSIAN_SIDECAR_HINTS: tuple[str, ...] = ("زیرنویس", "دوبله", "صوت")
_IGNORED_OUTPUT_DIRS: frozenset[str] = frozenset({"seriesmux_output", "cleaned_output"})

_SPAM_STREAM_TITLE_RE = re.compile(
    r"(?:https?://|www\.|\b[a-z0-9\-]+\.(?:ir|com|org|net|me|club|info|tv|xyz|site|dl)\b"
    r"|@\w{3,}|downloaded\s+from|t\.me/)",
    flags=re.IGNORECASE,
)

_STANDALONE_KEY_BASE = 10_001
_MULTI_SEASON_KEY_BASE = 100_000


def _is_sidecar_subdir_name(name: str) -> bool:
    lower = name.lower().strip()
    if not lower or lower in _IGNORED_OUTPUT_DIRS:
        return False
    if lower in _SIDECAR_DIR_TOKENS:
        return True
    if any(word in lower for word in _PERSIAN_SIDECAR_HINTS):
        return True
    tokens = [t for t in re.split(r"[\s._\-\[\]()]+", lower) if t]
    return any(
        t in _SIDECAR_DIR_TOKENS
        or t.startswith(("sub", "dub"))
        or t.endswith(("sub", "subs", "dub"))
        for t in tokens
    )


def _collapse_vobsub_companions(files: Iterable[Path]) -> list[Path]:
    """Normalize binary VobSub `.sub` paths to their companion `.idx` when present."""
    normalized: list[Path] = []
    for fpath in files:
        if fpath.suffix.lower() == ".sub" and is_binary_subtitle(fpath):
            idx_companion = resolve_vobsub_index(fpath)
            if idx_companion is not None:
                normalized.append(idx_companion.resolve())
                continue
        normalized.append(fpath)
    return sorted(set(normalized))


def resolve_batch_output_stems(
    episodes: list[EpisodeItem],
    series_name: str,
    default_season_num: int,
) -> dict[int, str]:
    """Compute collision-free output stems keyed by `item_key` across a sorted batch."""
    non_standalone = [e for e in episodes if not e.is_standalone]
    distinct_seasons = {
        e.season_num if e.season_num is not None else default_season_num for e in non_standalone
    }
    multi_season = len(distinct_seasons) > 1

    stems_by_key: dict[int, str] = {}
    used_lower: set[str] = set()

    for ep in episodes:
        if ep.custom_stem:
            base = ep.custom_stem
        elif ep.is_standalone:
            base = format_movie_stem(ep.video_path)
        else:
            season = (
                ep.season_num
                if (multi_season and ep.season_num is not None)
                else default_season_num
            )
            base = format_episode_stem(series_name, season, ep.episode_num)

        candidate = base
        counter = 2
        while candidate.lower() in used_lower:
            candidate = f"{base} ({counter})"
            counter += 1

        used_lower.add(candidate.lower())
        stems_by_key[ep.item_key] = candidate

    return stems_by_key


class SeriesProject:
    """Manages movies and TV episodes, internal/external track slots, and match previews."""

    def __init__(self, prober: ProberFn | None = None) -> None:
        self._prober: ProberFn = prober or probe_media_info
        self._slot_counter: int = 0
        self._standalone_counter: int = _STANDALONE_KEY_BASE
        self.series_name: str = "Series"
        self.season_num: int = 1
        self.output_dir: Path | None = None
        self.strip_global_metadata: bool = True
        self.strip_chapters: bool = False

        self.episodes: dict[int, EpisodeItem] = {}
        self.audio_slots: list[TrackSlot] = []
        self.subtitle_slots: list[TrackSlot] = []
        self._manual_attachments: set[tuple[str, int]] = set()
        self._metadata_initialized: bool = False

    @property
    def mode(self) -> ProjectMode:
        """Detect whether the current project holds standalone movies, a series, or nothing."""
        if not self.episodes:
            return ProjectMode.EMPTY
        if all(item.is_standalone for item in self.episodes.values()):
            return ProjectMode.MOVIE
        return ProjectMode.SERIES

    @property
    def series_episode_count(self) -> int:
        """Return count of non-standalone series episodes currently loaded."""
        return sum(1 for item in self.episodes.values() if not item.is_standalone)

    @property
    def has_multiple_seasons(self) -> bool:
        """Return True when loaded series episodes span two or more distinct seasons."""
        seasons = {
            item.season_num if item.season_num is not None else self.season_num
            for item in self.episodes.values()
            if not item.is_standalone
        }
        return len(seasons) > 1

    @property
    def show_season_master(self) -> bool:
        """Return True when the Season Defaults master row should be displayed."""
        return self.mode == ProjectMode.SERIES and self.series_episode_count > 1

    def season_master_slots(self, kind: MediaKind) -> list[TrackSlot]:
        """Return slots applicable to series episodes (excluding movie-only external slots)."""
        slots = self._get_slot_list(kind)
        result: list[TrackSlot] = []
        for slot in slots:
            if slot.origin == TrackOrigin.EXTERNAL and slot.episode_files:
                only_standalone = all(
                    k in self.episodes and self.episodes[k].is_standalone
                    for k in slot.episode_files
                )
                if only_standalone:
                    continue
            result.append(slot)
        return result

    def clear(self) -> None:
        """Reset all items, slots, and inferred metadata."""
        self._slot_counter = 0
        self._standalone_counter = _STANDALONE_KEY_BASE
        self.series_name = "Series"
        self.season_num = 1
        self.output_dir = None
        self.episodes.clear()
        self.audio_slots.clear()
        self.subtitle_slots.clear()
        self._manual_attachments.clear()
        self._metadata_initialized = False

    def _next_slot_id(self, prefix: str) -> str:
        self._slot_counter += 1
        return f"{prefix}_{self._slot_counter}"

    def _next_standalone_key(self) -> int:
        while self._standalone_counter in self.episodes:
            self._standalone_counter += 1
        key = self._standalone_counter
        self._standalone_counter += 1
        return key

    def _make_season_item_key(self, season_num: int, episode_num: int) -> int:
        candidate = _MULTI_SEASON_KEY_BASE + max(0, season_num) * 10_000 + episode_num
        while candidate in self.episodes:
            candidate += 1
        return candidate

    def _get_slot_list(self, kind: MediaKind) -> list[TrackSlot]:
        if kind == MediaKind.AUDIO:
            return self.audio_slots
        if kind == MediaKind.SUBTITLE:
            return self.subtitle_slots
        raise ValueError(f"Unsupported track kind: {kind}")

    def get_slot(self, slot_id: str) -> TrackSlot | None:
        """Look up a track slot across audio and subtitle lists by its ID."""
        for slot in (*self.audio_slots, *self.subtitle_slots):
            if slot.slot_id == slot_id:
                return slot
        return None

    def _resolve_video_episode_numbers(self, video_paths: list[Path]) -> dict[Path, int | None]:
        """Classify videos into episode numbers or None, filtering weak title numerals."""
        raw_ep: dict[Path, int | None] = {}
        strong: dict[Path, bool] = {}
        prefixes: dict[Path, str] = {}

        for vpath in video_paths:
            ep = extract_episode_num(vpath)
            raw_ep[vpath] = ep
            is_strong = has_strong_episode_marker(vpath) if ep is not None else False
            strong[vpath] = is_strong
            guessed_name, _ = guess_series_and_season(vpath)
            prefixes[vpath] = guessed_name.lower()

        existing_series_prefixes = {
            guess_series_and_season(it.video_path)[0].lower()
            for it in self.episodes.values()
            if not it.is_standalone
        }
        if self._metadata_initialized and self.mode == ProjectMode.SERIES:
            existing_series_prefixes.add(sanitize_series_name(self.series_name).lower())

        resolved: dict[Path, int | None] = {}
        for vpath in video_paths:
            ep = raw_ep[vpath]
            if ep is None:
                resolved[vpath] = None
                continue
            if strong[vpath]:
                resolved[vpath] = ep
                continue

            prefix = prefixes[vpath]
            has_sibling = prefix in existing_series_prefixes or any(
                other != vpath
                and raw_ep[other] is not None
                and raw_ep[other] != ep
                and prefixes[other] == prefix
                and prefix != "series"
                for other in video_paths
            )
            resolved[vpath] = ep if has_sibling else None

        return resolved

    def _find_matching_episode_key(
        self, ep_num: int, detected_season: int | None
    ) -> tuple[int, bool]:
        """Locate an existing `item_key` to replace or allocate a conflict-free new key."""
        eff_season = detected_season if detected_season is not None else self.season_num

        for key, existing in self.episodes.items():
            if existing.is_standalone or existing.episode_num != ep_num:
                continue
            existing_season = (
                existing.season_num if existing.season_num is not None else self.season_num
            )
            if detected_season is None and existing.season_num is None:
                return key, True
            if existing_season == eff_season:
                return key, True

        if ep_num not in self.episodes and (
            not self._metadata_initialized or eff_season == self.season_num
        ):
            return ep_num, False

        if ep_num in self.episodes and self.episodes[ep_num].is_standalone:
            # Move unlikely standalone key collision out of the way? Standalone starts at 10_001.
            pass

        if ep_num not in self.episodes and self.series_episode_count == 0:
            return ep_num, False

        return self._make_season_item_key(eff_season, ep_num), False

    def add_paths(
        self,
        paths: Iterable[str | Path],
        auto_discover_sidecars: bool = True,
    ) -> AddPathsReport:
        """Add any combination of folders and files (movies, episodes, audio, subtitles)."""
        report = AddPathsReport()
        video_files: list[Path] = []
        audio_files: list[Path] = []
        sub_files: list[Path] = []

        for raw_path in paths:
            p = Path(raw_path).expanduser().resolve()
            if not p.exists():
                report.warnings.append(f"Path not found: {p}")
                continue
            if p.is_file():
                self._bucket_file(p, video_files, audio_files, sub_files)
            elif p.is_dir():
                self._scan_directory(
                    p,
                    video_files,
                    audio_files,
                    sub_files,
                    include_sidecars=auto_discover_sidecars,
                )

        unique_videos = sorted(set(video_files))
        ep_map = self._resolve_video_episode_numbers(unique_videos)

        for vpath in unique_videos:
            ep_num = ep_map[vpath]
            if ep_num is not None:
                detected_season = extract_season_num(vpath)
                if not self._metadata_initialized or (
                    self.series_name == "Series" and self.series_episode_count == 0
                ):
                    guessed_name, guessed_season = guess_series_and_season(vpath)
                    self.series_name = guessed_name
                    self.season_num = (
                        detected_season if detected_season is not None else guessed_season
                    )
                    if self.output_dir is None:
                        self.output_dir = vpath.parent / "SeriesMux_Output"
                    self._metadata_initialized = True

                eff_season = detected_season if detected_season is not None else self.season_num
                item_key, is_replacement = self._find_matching_episode_key(
                    ep_num, detected_season
                )
                item = EpisodeItem(
                    episode_num=ep_num,
                    video_path=vpath,
                    is_standalone=False,
                    season_num=eff_season,
                    item_key=item_key,
                )
                self._probe_item(item, report)

                if is_replacement:
                    old_name = self.episodes[item_key].video_path.name
                    report.replaced_episodes.append(item_key)
                    report.warnings.append(
                        f"S{eff_season:02d}E{ep_num:02d} replaced: '{old_name}' -> '{vpath.name}'."
                    )
                else:
                    report.added_episodes.append(item_key)

                self.episodes[item_key] = item
                self._sync_internal_slots_from_episode(item)
            else:
                existing_key = next(
                    (
                        k
                        for k, existing in self.episodes.items()
                        if existing.is_standalone and existing.video_path == vpath
                    ),
                    None,
                )
                item_key = (
                    existing_key if existing_key is not None else self._next_standalone_key()
                )
                item = EpisodeItem(
                    episode_num=item_key,
                    video_path=vpath,
                    is_standalone=True,
                    custom_stem=format_movie_stem(vpath),
                    item_key=item_key,
                )
                self._probe_item(item, report)

                if existing_key is not None:
                    report.replaced_episodes.append(item_key)
                else:
                    report.added_movies.append(item_key)

                self.episodes[item_key] = item
                self._sync_internal_slots_from_episode(item)

                if self.output_dir is None:
                    self.output_dir = vpath.parent / "SeriesMux_Output"
                if not self._metadata_initialized:
                    self._metadata_initialized = True

        if audio_files:
            grouped_audio = self._group_external_audio(sorted(set(audio_files)))
            for (lang, label, source_label), files in grouped_audio.items():
                self._ingest_grouped_external(
                    files=files,
                    kind=MediaKind.AUDIO,
                    lang=lang,
                    label=label,
                    source_label=source_label,
                    report=report,
                )

        if sub_files:
            clean_subs = _collapse_vobsub_companions(sub_files)
            grouped_subs = self._group_external_subtitles(clean_subs)
            for (lang, label, source_label), files in grouped_subs.items():
                self._ingest_grouped_external(
                    files=files,
                    kind=MediaKind.SUBTITLE,
                    lang=lang,
                    label=label,
                    source_label=source_label,
                    report=report,
                )

        return report

    def add_external_paths(
        self,
        paths: Iterable[str | Path],
        kind: MediaKind,
    ) -> tuple[list[TrackSlot], list[Path]]:
        """Ingest external audio/subtitle files or folders with language grouping and dedup."""
        if kind not in {MediaKind.AUDIO, MediaKind.SUBTITLE}:
            raise ValueError("External track sources must be AUDIO or SUBTITLE.")

        collected: list[Path] = []
        for raw_path in paths:
            p = Path(raw_path).expanduser().resolve()
            if not p.exists():
                continue
            if p.is_file() and classify_media_path(p) == kind:
                collected.append(p)
            elif p.is_dir():
                for child in sorted(p.iterdir()):
                    if child.is_file() and classify_media_path(child) == kind:
                        collected.append(child)
                    elif child.is_dir() and _is_sidecar_subdir_name(child.name):
                        for sub_child in sorted(child.iterdir()):
                            if sub_child.is_file() and classify_media_path(sub_child) == kind:
                                collected.append(sub_child)

        unique_files = (
            _collapse_vobsub_companions(collected)
            if kind == MediaKind.SUBTITLE
            else sorted(set(collected))
        )
        if not unique_files:
            return [], []

        grouped = (
            self._group_external_subtitles(unique_files)
            if kind == MediaKind.SUBTITLE
            else self._group_external_audio(unique_files)
        )

        temp_report = AddPathsReport()
        before_ids = {s.slot_id for s in self._get_slot_list(kind)}
        touched_slots: list[TrackSlot] = []

        for (lang, label, source_label), group_files in grouped.items():
            self._ingest_grouped_external(
                files=group_files,
                kind=kind,
                lang=lang,
                label=label,
                source_label=source_label,
                report=temp_report,
            )

        for slot in self._get_slot_list(kind):
            if slot.slot_id not in before_ids or slot.slot_id in temp_report.created_slots:
                touched_slots.append(slot)

        if not touched_slots and temp_report.matched_external_count > 0:
            touched_slots = [
                s for s in self._get_slot_list(kind) if s.origin == TrackOrigin.EXTERNAL
            ]

        return touched_slots, temp_report.unmatched_external_files

    def _is_file_already_attached(self, kind: MediaKind, item_key: int, fpath: Path) -> bool:
        resolved = fpath.resolve()
        for slot in self._get_slot_list(kind):
            if slot.origin == TrackOrigin.EXTERNAL:
                existing = slot.episode_files.get(item_key)
                if existing is not None and existing.resolve() == resolved:
                    return True
        return False

    def _ingest_grouped_external(
        self,
        files: list[Path],
        kind: MediaKind,
        lang: str,
        label: str,
        source_label: str,
        report: AddPathsReport,
    ) -> None:
        """Route external tracks cleanly: independent slots per movie, shared slots for series."""
        standalone_files: list[tuple[int, Path]] = []
        series_files: list[Path] = []
        unmatched: list[Path] = []

        for fpath in files:
            key = self._match_external_file_key(fpath)
            if key is not None and key in self.episodes and self.episodes[key].is_standalone:
                standalone_files.append((key, fpath))
            elif key is not None:
                if self._is_file_already_attached(kind, key, fpath):
                    continue
                series_files.append(fpath)
            else:
                unmatched.append(fpath)

        for movie_key, fpath in standalone_files:
            if self._is_file_already_attached(kind, movie_key, fpath):
                continue
            slot = self._create_standalone_external_slot(
                movie_key=movie_key,
                fpath=fpath,
                kind=kind,
                title=label,
                language=lang,
                source_label=source_label,
            )
            report.created_slots.append(slot.slot_id)
            report.matched_external_count += 1

        if series_files:
            slot_list = self._get_slot_list(kind)
            before_ids = {s.slot_id for s in slot_list}
            slot, extra_unmatched = self.add_external_track_source(
                series_files,
                kind=kind,
                title=label,
                language=lang,
                source_label=source_label,
            )
            if slot:
                if slot.slot_id not in before_ids:
                    report.created_slots.append(slot.slot_id)
                report.matched_external_count += len(series_files) - len(extra_unmatched)
            unmatched.extend(extra_unmatched)

        report.unmatched_external_files.extend(unmatched)

    def _create_standalone_external_slot(
        self,
        movie_key: int,
        fpath: Path,
        kind: MediaKind,
        title: str,
        language: str,
        source_label: str,
    ) -> TrackSlot:
        slot_list = self._get_slot_list(kind)
        for existing in slot_list:
            if (
                existing.origin == TrackOrigin.EXTERNAL
                and existing.episode_files.get(movie_key) == fpath
            ):
                return existing

        prefix = "ext_a" if kind == MediaKind.AUDIO else "ext_s"
        slot = TrackSlot(
            slot_id=self._next_slot_id(prefix),
            kind=kind,
            origin=TrackOrigin.EXTERNAL,
            title=title,
            language=language,
            enabled=True,
            source_label=source_label,
            episode_files={movie_key: fpath},
        )
        slot_list.append(slot)
        return slot

    def _probe_item(self, item: EpisodeItem, report: AddPathsReport) -> None:
        try:
            probe_res = self._prober(item.video_path)
            if isinstance(probe_res, MediaProbeInfo):
                int_audios = probe_res.audios
                int_subs = probe_res.subtitles
                item.duration_seconds = probe_res.duration_seconds
                item.has_attachments = probe_res.has_attachments
            elif len(probe_res) == 4:
                int_audios, int_subs, duration, has_att = probe_res
                item.duration_seconds = float(duration)
                item.has_attachments = bool(has_att)
            elif len(probe_res) == 3:
                int_audios, int_subs, duration = probe_res
                item.duration_seconds = float(duration)
            else:
                int_audios, int_subs = probe_res
            item.internal_audios = list(int_audios)
            item.internal_subs = list(int_subs)
            item.probed = True
        except MediaProbeError as exc:
            report.warnings.append(str(exc))

    def _match_series_episode_key(self, fpath: Path, ep_num: int) -> int | None:
        """Match an external file with episode `ep_num` to the proper season's `item_key`."""
        series_items = [it for it in self.episodes.values() if not it.is_standalone]
        candidates = [it for it in series_items if it.episode_num == ep_num]
        if not candidates:
            return ep_num if self.mode != ProjectMode.MOVIE else None
        if len(candidates) == 1 and not self.has_multiple_seasons:
            return candidates[0].item_key

        file_season = extract_season_num(fpath)
        if file_season is None and fpath.parent and fpath.parent.parent:
            file_season = extract_season_num(fpath.parent.parent / fpath.name)

        if file_season is not None:
            for it in candidates:
                eff_season = it.season_num if it.season_num is not None else self.season_num
                if eff_season == file_season:
                    return it.item_key
            if self.has_multiple_seasons:
                return None

        if len(candidates) == 1:
            return candidates[0].item_key

        # Disambiguate multi-season candidates by parent directory affinity
        for it in candidates:
            if fpath.parent == it.video_path.parent or fpath.parent.parent == it.video_path.parent:
                return it.item_key
        return candidates[0].item_key

    def _match_external_file_key(self, fpath: Path) -> int | None:
        """Resolve which episode or standalone movie `item_key` an external track belongs to."""
        ep = extract_episode_num(fpath)
        if ep is not None:
            matched_ep_key = self._match_series_episode_key(fpath, ep)
            if matched_ep_key is not None:
                return matched_ep_key

        standalones = [it for it in self.episodes.values() if it.is_standalone]
        if len(standalones) == 1 and self.mode == ProjectMode.MOVIE:
            return standalones[0].item_key

        if standalones:
            scored: list[tuple[float, int]] = []
            for movie in standalones:
                score = compute_name_similarity(fpath, movie.video_path)
                if fpath.parent == movie.video_path.parent:
                    score += 0.25
                elif fpath.parent.parent == movie.video_path.parent:
                    score += 0.15
                scored.append((score, movie.item_key))

            scored.sort(key=lambda pair: pair[0], reverse=True)
            best_score, best_key = scored[0]
            second_score = scored[1][0] if len(scored) > 1 else 0.0
            if best_score >= 0.45 and (best_score - second_score) >= 0.15:
                return best_key

            if self.mode == ProjectMode.MOVIE:
                same_dir = [m for m in standalones if m.video_path.parent == fpath.parent]
                if len(same_dir) == 1:
                    return same_dir[0].item_key

        return None

    def add_external_track_source(
        self,
        paths: Iterable[str | Path],
        kind: MediaKind,
        title: str | None = None,
        language: str | None = None,
        source_label: str | None = None,
        force_new_slot: bool = False,
    ) -> tuple[TrackSlot | None, list[Path]]:
        """Create or smart-merge an external audio/subtitle TrackSlot from files or folders."""
        if kind not in {MediaKind.AUDIO, MediaKind.SUBTITLE}:
            raise ValueError("External track sources must be AUDIO or SUBTITLE.")

        collected: list[Path] = []
        folder_names: set[str] = set()

        for raw_path in paths:
            p = Path(raw_path).expanduser().resolve()
            if not p.exists():
                continue
            if p.is_file() and classify_media_path(p) == kind:
                collected.append(p)
                folder_names.add(p.parent.name)
            elif p.is_dir():
                folder_names.add(p.name)
                for child in sorted(p.iterdir()):
                    if child.is_file() and classify_media_path(child) == kind:
                        collected.append(child)

        unique_files = (
            _collapse_vobsub_companions(collected)
            if kind == MediaKind.SUBTITLE
            else sorted(set(collected))
        )
        if not unique_files:
            return None, []

        detected_lang, detected_label = self._infer_external_metadata(unique_files[0], kind)
        final_lang = normalize_lang_code(language, fallback=detected_lang)
        final_title = (title or detected_label).strip() or detected_label
        final_source = source_label or (
            next(iter(folder_names)) if len(folder_names) == 1 else "Multiple Folders"
        )

        episode_files: dict[int, Path] = {}
        unmatched: list[Path] = []
        for fpath in unique_files:
            key = self._match_external_file_key(fpath)
            if key is not None:
                if self._is_file_already_attached(kind, key, fpath):
                    existing_slot = next(
                        (
                            s
                            for s in self._get_slot_list(kind)
                            if s.origin == TrackOrigin.EXTERNAL
                            and s.episode_files.get(key) is not None
                            and s.episode_files[key].resolve() == fpath.resolve()
                        ),
                        None,
                    )
                    if len(unique_files) == 1 and existing_slot is not None:
                        return existing_slot, []
                    continue
                episode_files[key] = fpath
            else:
                unmatched.append(fpath)

        if not episode_files and not unmatched:
            existing_same_lang = next(
                (
                    s
                    for s in self._get_slot_list(kind)
                    if s.origin == TrackOrigin.EXTERNAL and s.language == final_lang
                ),
                None,
            )
            return existing_same_lang, []

        targets_standalone = any(
            k in self.episodes and self.episodes[k].is_standalone for k in episode_files
        )
        slot_list = self._get_slot_list(kind)
        if not force_new_slot and not targets_standalone and episode_files:
            for existing in slot_list:
                existing_has_standalone = any(
                    k in self.episodes and self.episodes[k].is_standalone
                    for k in existing.episode_files
                )
                if (
                    existing.origin == TrackOrigin.EXTERNAL
                    and not existing_has_standalone
                    and existing.language == final_lang
                    and existing.episode_files.keys().isdisjoint(episode_files.keys())
                ):
                    existing.episode_files.update(episode_files)
                    existing.unmatched_files.extend(unmatched)
                    if existing.source_label != final_source:
                        existing.source_label = "Multiple Folders"
                    return existing, unmatched

        prefix = "ext_a" if kind == MediaKind.AUDIO else "ext_s"
        slot = TrackSlot(
            slot_id=self._next_slot_id(prefix),
            kind=kind,
            origin=TrackOrigin.EXTERNAL,
            title=final_title,
            language=final_lang,
            enabled=True,
            source_label=final_source,
            episode_files=episode_files,
            unmatched_files=unmatched,
        )
        slot_list.append(slot)
        return slot, unmatched

    def attach_file_to_episode(
        self,
        episode_num: int,
        file_path: str | Path,
        slot_id: str | None = None,
    ) -> TrackSlot:
        """Attach a single audio or subtitle file directly to an episode or movie."""
        if episode_num not in self.episodes:
            raise KeyError(f"Item {episode_num} is not in the project.")

        item = self.episodes[episode_num]
        p = Path(file_path).expanduser().resolve()
        kind = classify_media_path(p)
        if kind not in {MediaKind.AUDIO, MediaKind.SUBTITLE}:
            raise ValueError(f"Unsupported track file for attachment: '{p.name}'")

        if kind == MediaKind.SUBTITLE and p.suffix.lower() == ".sub" and is_binary_subtitle(p):
            idx_companion = resolve_vobsub_index(p)
            if idx_companion is not None:
                p = idx_companion.resolve()

        target_slot: TrackSlot | None = None
        if slot_id is not None:
            candidate = self.get_slot(slot_id)
            if (
                candidate is None
                or candidate.origin != TrackOrigin.EXTERNAL
                or candidate.kind != kind
            ):
                raise ValueError(f"Invalid external target slot '{slot_id}' for {kind.value}.")
            target_slot = candidate
        else:
            lang, label = self._infer_external_metadata(p, kind)
            slot_list = self._get_slot_list(kind)
            if item.is_standalone:
                existing_same = next(
                    (
                        s
                        for s in slot_list
                        if s.origin == TrackOrigin.EXTERNAL
                        and s.episode_files.get(episode_num) == p
                    ),
                    None,
                )
                if existing_same is not None:
                    target_slot = existing_same
                else:
                    prefix = "ext_a" if kind == MediaKind.AUDIO else "ext_s"
                    target_slot = TrackSlot(
                        slot_id=self._next_slot_id(prefix),
                        kind=kind,
                        origin=TrackOrigin.EXTERNAL,
                        title=label,
                        language=lang,
                        enabled=True,
                        source_label="Manual Drop",
                    )
                    slot_list.append(target_slot)
            else:
                same_lang_slots = [
                    s
                    for s in slot_list
                    if s.origin == TrackOrigin.EXTERNAL
                    and s.language == lang
                    and not any(
                        k in self.episodes and self.episodes[k].is_standalone
                        for k in s.episode_files
                    )
                ]
                missing_slot = next(
                    (s for s in same_lang_slots if episode_num not in s.episode_files), None
                )
                if missing_slot is not None:
                    target_slot = missing_slot
                elif same_lang_slots:
                    target_slot = same_lang_slots[0]
                else:
                    prefix = "ext_a" if kind == MediaKind.AUDIO else "ext_s"
                    target_slot = TrackSlot(
                        slot_id=self._next_slot_id(prefix),
                        kind=kind,
                        origin=TrackOrigin.EXTERNAL,
                        title=label,
                        language=lang,
                        enabled=True,
                        source_label="Manual Drop",
                    )
                    slot_list.append(target_slot)

        target_slot.episode_files[episode_num] = p
        if p in target_slot.unmatched_files:
            target_slot.unmatched_files.remove(p)
        self._manual_attachments.add((target_slot.slot_id, episode_num))
        return target_slot

    def detach_episode_file(self, episode_num: int, slot_id: str) -> bool:
        """Remove the external file assigned to `episode_num` in `slot_id`."""
        slot = self.get_slot(slot_id)
        if slot is None or slot.origin != TrackOrigin.EXTERNAL:
            return False
        item = self.episodes.get(episode_num)
        was_standalone = item.is_standalone if item is not None else False
        removed = slot.episode_files.pop(episode_num, None) is not None
        self._manual_attachments.discard((slot_id, episode_num))
        should_drop_empty = self.mode == ProjectMode.MOVIE or was_standalone
        if removed and not slot.episode_files and should_drop_empty:
            self.remove_slot(slot_id)
        return removed

    def set_slot_enabled_all(self, slot_id: str, enabled: bool) -> bool:
        """Toggle a track slot across the entire season and clear per-item overrides for it."""
        slot = self.get_slot(slot_id)
        if slot is None:
            return False
        slot.enabled = enabled
        for item in self.episodes.values():
            if not item.is_standalone:
                item.disabled_slot_ids.discard(slot_id)
                item.enabled_slot_ids.discard(slot_id)
        return True

    def set_item_slot_enabled(self, episode_num: int, slot_id: str, enabled: bool) -> bool:
        """Toggle a track for one specific movie/episode (or globally if only one item exists)."""
        item = self.episodes.get(episode_num)
        slot = self.get_slot(slot_id)
        if item is None or slot is None:
            return False

        if len(self.episodes) <= 1:
            slot.enabled = enabled
            item.disabled_slot_ids.discard(slot_id)
            item.enabled_slot_ids.discard(slot_id)
            return True

        if enabled == slot.enabled:
            item.disabled_slot_ids.discard(slot_id)
            item.enabled_slot_ids.discard(slot_id)
        elif enabled:
            item.enabled_slot_ids.add(slot_id)
            item.disabled_slot_ids.discard(slot_id)
        else:
            item.disabled_slot_ids.add(slot_id)
            item.enabled_slot_ids.discard(slot_id)
        return True

    def set_slot_title_all(self, slot_id: str, new_title: str) -> bool:
        """Rename a track slot globally across the season and clear per-episode overrides."""
        slot = self.get_slot(slot_id)
        cleaned = new_title.strip()
        if slot is None or not cleaned:
            return False
        slot.title = cleaned
        for item in self.episodes.values():
            if not item.is_standalone:
                item.title_overrides.pop(slot_id, None)
        return True

    def set_item_slot_title(self, episode_num: int, slot_id: str, new_title: str) -> bool:
        """Rename a track title for a specific movie/item without affecting other movies."""
        item = self.episodes.get(episode_num)
        slot = self.get_slot(slot_id)
        cleaned = new_title.strip()
        if item is None or slot is None or not cleaned:
            return False
        if len(self.episodes) <= 1 or (
            slot.origin == TrackOrigin.EXTERNAL and set(slot.episode_files.keys()) == {episode_num}
        ):
            slot.title = cleaned
            item.title_overrides.pop(slot_id, None)
        else:
            item.title_overrides[slot_id] = cleaned
        return True

    def set_slot_lang_all(self, slot_id: str, new_lang: str) -> str | None:
        """Update a track slot's ISO 639-2 language globally across the season."""
        slot = self.get_slot(slot_id)
        if slot is None or not new_lang.strip():
            return None
        normalized = normalize_lang_code(new_lang, fallback="und")
        slot.language = normalized
        for item in self.episodes.values():
            if not item.is_standalone:
                item.lang_overrides.pop(slot_id, None)
        return normalized

    def set_item_slot_lang(self, episode_num: int, slot_id: str, new_lang: str) -> str | None:
        """Update a track's ISO 639-2 language for a specific movie/item independently."""
        item = self.episodes.get(episode_num)
        slot = self.get_slot(slot_id)
        if item is None or slot is None or not new_lang.strip():
            return None
        normalized = normalize_lang_code(new_lang, fallback="und")
        if len(self.episodes) <= 1 or (
            slot.origin == TrackOrigin.EXTERNAL and set(slot.episode_files.keys()) == {episode_num}
        ):
            slot.language = normalized
            item.lang_overrides.pop(slot_id, None)
        else:
            item.lang_overrides[slot_id] = normalized
        return normalized

    def reorder_slot(self, kind: MediaKind, from_index: int, to_index: int) -> None:
        """Move a track slot globally and reset per-episode order overrides for that kind."""
        slots = self._get_slot_list(kind)
        if not (0 <= from_index < len(slots) and 0 <= to_index < len(slots)):
            raise IndexError("Slot index out of range.")
        if from_index == to_index:
            return
        item = slots.pop(from_index)
        slots.insert(to_index, item)
        for ep in self.episodes.values():
            if not ep.is_standalone:
                if kind == MediaKind.AUDIO:
                    ep.audio_order = None
                else:
                    ep.subtitle_order = None

    def move_slot_by_id(self, kind: MediaKind, source_slot_id: str, target_slot_id: str) -> None:
        """Move `source_slot_id` to the current global position of `target_slot_id`."""
        slots = self._get_slot_list(kind)
        ids = [s.slot_id for s in slots]
        if source_slot_id not in ids or target_slot_id not in ids:
            return
        self.reorder_slot(kind, ids.index(source_slot_id), ids.index(target_slot_id))

    def move_item_slot_by_id(
        self,
        episode_num: int,
        kind: MediaKind,
        source_slot_id: str,
        target_slot_id: str,
    ) -> None:
        """Reorder tracks independently for a single movie/item without touching other movies."""
        item = self.episodes.get(episode_num)
        if item is None or source_slot_id == target_slot_id:
            return

        global_slots = self._get_slot_list(kind)
        current_ordered = [s.slot_id for s in item.ordered_slots(kind, global_slots)]
        if source_slot_id not in current_ordered or target_slot_id not in current_ordered:
            return

        src_idx = current_ordered.index(source_slot_id)
        dst_idx = current_ordered.index(target_slot_id)
        moved = current_ordered.pop(src_idx)
        current_ordered.insert(dst_idx, moved)

        if kind == MediaKind.AUDIO:
            item.audio_order = current_ordered
        else:
            item.subtitle_order = current_ordered

    def remove_slot(self, slot_id: str) -> bool:
        """Delete an external track slot by ID (internal slots are disabled instead)."""
        for slot_list in (self.audio_slots, self.subtitle_slots):
            for idx, slot in enumerate(slot_list):
                if slot.slot_id == slot_id:
                    if slot.origin == TrackOrigin.INTERNAL:
                        slot.enabled = False
                        return True
                    slot_list.pop(idx)
                    self._manual_attachments = {
                        pair for pair in self._manual_attachments if pair[0] != slot_id
                    }
                    for item in self.episodes.values():
                        item.disabled_slot_ids.discard(slot_id)
                        item.enabled_slot_ids.discard(slot_id)
                        item.title_overrides.pop(slot_id, None)
                        item.lang_overrides.pop(slot_id, None)
                        if item.audio_order and slot_id in item.audio_order:
                            item.audio_order = [s for s in item.audio_order if s != slot_id]
                        if item.subtitle_order and slot_id in item.subtitle_order:
                            item.subtitle_order = [s for s in item.subtitle_order if s != slot_id]
                    return True
        return False

    def remove_episode(self, episode_num: int) -> bool:
        """Remove a movie or episode from the batch."""
        removed_item = self.episodes.pop(episode_num, None)
        removed = removed_item is not None
        if removed:
            was_standalone = removed_item.is_standalone if removed_item else False
            for slot in list((*self.audio_slots, *self.subtitle_slots)):
                if slot.origin == TrackOrigin.EXTERNAL:
                    slot.episode_files.pop(episode_num, None)
                    self._manual_attachments.discard((slot.slot_id, episode_num))
                    if not slot.episode_files and (
                        self.mode == ProjectMode.MOVIE or was_standalone
                    ):
                        self.remove_slot(slot.slot_id)
            if not self.episodes:
                self.audio_slots.clear()
                self.subtitle_slots.clear()
                self._manual_attachments.clear()
                self._metadata_initialized = False
        return removed

    def rename_item_output(self, episode_num: int, new_stem: str) -> str:
        """Set a custom output filename stem (empty string resets series episode default)."""
        item = self.episodes.get(episode_num)
        if item is None:
            raise KeyError(f"Item {episode_num} does not exist.")
        trimmed = new_stem.strip()
        if not trimmed and not item.is_standalone:
            item.custom_stem = None
            eff_season = (
                item.season_num
                if (self.has_multiple_seasons and item.season_num is not None)
                else self.season_num
            )
            return format_episode_stem(self.series_name, eff_season, item.episode_num)
        sanitized = sanitize_output_stem(trimmed, fallback=format_movie_stem(item.video_path))
        item.custom_stem = sanitized
        return sanitized

    def renumber_episode(self, old_num: int, new_num: int) -> int:
        """Manually reassign an episode's number (also converts a standalone movie to episode)."""
        if old_num not in self.episodes:
            raise KeyError(f"Episode {old_num} does not exist.")
        if new_num < 0:
            raise ValueError("Episode number must be non-negative.")
        current = self.episodes[old_num]
        if old_num == new_num and not current.is_standalone:
            return old_num

        target_season = (
            current.season_num if current.season_num is not None else self.season_num
        )
        for key, other in self.episodes.items():
            if key == old_num or other.is_standalone:
                continue
            other_season = other.season_num if other.season_num is not None else self.season_num
            if other.episode_num == new_num and other_season == target_season:
                raise ValueError(f"Episode {new_num:02d} already exists in the project.")

        item = self.episodes.pop(old_num)
        was_standalone = item.is_standalone
        new_key = (
            new_num
            if new_num not in self.episodes
            else self._make_season_item_key(target_season, new_num)
        )
        item.episode_num = new_num
        item.item_key = new_key
        item.is_standalone = False
        if item.season_num is None:
            item.season_num = target_season
        if was_standalone:
            item.custom_stem = None
            if self.series_name == "Series":
                guessed_name, guessed_season = guess_series_and_season(item.video_path)
                if guessed_name != "Series":
                    self.series_name = guessed_name
                    self.season_num = guessed_season
                    item.season_num = guessed_season
        self.episodes[new_key] = item

        slots_to_merge: list[TrackSlot] = []
        for slot in (*self.audio_slots, *self.subtitle_slots):
            should_move = (
                was_standalone or (slot.slot_id, old_num) in self._manual_attachments
            ) and old_num in slot.episode_files
            if should_move:
                file_path = slot.episode_files.pop(old_num)
                slot.episode_files[new_key] = file_path
                if (slot.slot_id, old_num) in self._manual_attachments or was_standalone:
                    self._manual_attachments.discard((slot.slot_id, old_num))
                    self._manual_attachments.add((slot.slot_id, new_key))
                if was_standalone and set(slot.episode_files.keys()) == {new_key}:
                    slots_to_merge.append(slot)

        # Merge converted standalone external slots into matching season-wide external slots
        for src_slot in slots_to_merge:
            slot_list = self._get_slot_list(src_slot.kind)
            merge_target = next(
                (
                    s
                    for s in slot_list
                    if s.slot_id != src_slot.slot_id
                    and s.origin == TrackOrigin.EXTERNAL
                    and s.language == src_slot.language
                    and new_key not in s.episode_files
                    and not any(
                        k in self.episodes and self.episodes[k].is_standalone
                        for k in s.episode_files
                    )
                ),
                None,
            )
            if merge_target is not None:
                merge_target.episode_files[new_key] = src_slot.episode_files[new_key]
                self._manual_attachments.discard((src_slot.slot_id, new_key))
                self._manual_attachments.add((merge_target.slot_id, new_key))
                self.remove_slot(src_slot.slot_id)

        return new_key

    def sorted_episodes(self) -> list[EpisodeItem]:
        """Return all series episodes (by season & episode) followed by standalone movies."""
        return sorted(
            self.episodes.values(),
            key=lambda e: (
                1 if e.is_standalone else 0,
                e.season_num if e.season_num is not None else self.season_num,
                e.episode_num,
                e.item_key,
            ),
        )

    def get_match_preview(self) -> list[EpisodeMatchRow]:
        """Build the per-item preview matrix showing matched, disabled, and missing tracks."""
        rows: list[EpisodeMatchRow] = []
        items = self.sorted_episodes()
        stems_by_key = resolve_batch_output_stems(items, self.series_name, self.season_num)
        standalone_count = sum(1 for it in items if it.is_standalone)
        multi_season = self.has_multiple_seasons
        standalone_idx = 0

        master_audios = self.season_master_slots(MediaKind.AUDIO)
        master_subs = self.season_master_slots(MediaKind.SUBTITLE)

        for ep in items:
            stem = stems_by_key[ep.item_key]
            if ep.is_standalone:
                standalone_idx += 1
                ordered_audios = ep.ordered_slots(MediaKind.AUDIO, self.audio_slots)
                ordered_subs = ep.ordered_slots(MediaKind.SUBTITLE, self.subtitle_slots)
                badge = "Movie" if standalone_count == 1 else f"Movie {standalone_idx}"
                audio_cells = self._evaluate_standalone_cells(ep, ordered_audios)
                sub_cells = self._evaluate_standalone_cells(ep, ordered_subs)
            else:
                ordered_audios = ep.ordered_slots(MediaKind.AUDIO, master_audios)
                ordered_subs = ep.ordered_slots(MediaKind.SUBTITLE, master_subs)
                eff_season = ep.season_num if ep.season_num is not None else self.season_num
                ep_w = 4 if ep.episode_num >= 1000 else (3 if ep.episode_num >= 100 else 2)
                if multi_season:
                    badge = f"S{eff_season:02d}E{ep.episode_num:0{ep_w}d}"
                else:
                    badge = f"E{ep.episode_num:0{ep_w}d}"
                audio_cells = [self._evaluate_cell(ep, slot) for slot in ordered_audios]
                sub_cells = [self._evaluate_cell(ep, slot) for slot in ordered_subs]

            rows.append(
                EpisodeMatchRow(
                    episode_num=ep.episode_num,
                    video_path=ep.video_path,
                    output_filename=f"{stem}.mkv",
                    audio_cells=audio_cells,
                    subtitle_cells=sub_cells,
                    is_standalone=ep.is_standalone,
                    display_badge=badge,
                    custom_stem=ep.custom_stem,
                    season_num=ep.season_num,
                    item_key=ep.item_key,
                )
            )
        return rows

    def build_mux_config(self, output_dir: Path | None = None) -> MuxConfig:
        """Create an isolated snapshot of the current settings for safe background muxing."""
        resolved_out = output_dir or self.output_dir
        if resolved_out is None:
            raise ValueError("Output directory must be set before starting mux.")
        return MuxConfig(
            series_name=self.series_name,
            season_num=self.season_num,
            output_dir=Path(resolved_out),
            audio_slots=deepcopy(self.audio_slots),
            subtitle_slots=deepcopy(self.subtitle_slots),
            strip_global_metadata=self.strip_global_metadata,
            strip_chapters=self.strip_chapters,
        )

    def _evaluate_standalone_cells(
        self, ep: EpisodeItem, slots: list[TrackSlot]
    ) -> list[SlotMatchCell]:
        """Include only internal streams present on this movie and external files attached to it."""
        cells: list[SlotMatchCell] = []
        for slot in slots:
            if slot.origin == TrackOrigin.INTERNAL:
                idx = slot.internal_stream_index or 0
                if ep.probed and not ep.has_internal_stream(slot.kind, idx):
                    continue
                cells.append(self._evaluate_cell(ep, slot))
            elif ep.item_key in slot.episode_files:
                cells.append(self._evaluate_cell(ep, slot))
        return cells

    def _evaluate_cell(self, ep: EpisodeItem, slot: TrackSlot) -> SlotMatchCell:
        item_enabled = ep.is_slot_enabled(slot)
        is_override = ep.has_slot_override(slot)
        eff_title = ep.effective_slot_title(slot)
        eff_lang = ep.effective_slot_language(slot)

        if slot.origin == TrackOrigin.INTERNAL:
            idx = slot.internal_stream_index or 0
            stream = ep.get_internal_stream(slot.kind, idx)
            codec = stream.codec if stream else slot.codec
            present = (not ep.probed) or ep.has_internal_stream(slot.kind, idx)
            if not item_enabled:
                status = MatchStatus.DISABLED
            else:
                status = MatchStatus.MATCHED if present else MatchStatus.MISSING
            return SlotMatchCell(
                slot_id=slot.slot_id,
                slot_title=eff_title,
                kind=slot.kind,
                origin=slot.origin,
                status=status,
                language=eff_lang,
                codec=codec,
                source_label=stream.format_summary() if stream else slot.source_label,
                item_enabled=item_enabled,
                is_override=is_override,
            )

        ext_path = slot.episode_files.get(ep.item_key)
        if not item_enabled:
            status = MatchStatus.DISABLED
        else:
            status = MatchStatus.MATCHED if ext_path is not None else MatchStatus.MISSING

        return SlotMatchCell(
            slot_id=slot.slot_id,
            slot_title=eff_title,
            kind=slot.kind,
            origin=slot.origin,
            status=status,
            file_path=ext_path,
            language=eff_lang,
            source_label=slot.source_label,
            item_enabled=item_enabled,
            is_override=is_override,
        )

    def _sync_internal_slots_from_episode(self, ep: EpisodeItem) -> None:
        existing_audio_by_idx = {
            s.internal_stream_index: s
            for s in self.audio_slots
            if s.origin == TrackOrigin.INTERNAL and s.internal_stream_index is not None
        }
        used_audio_titles: set[str] = {s.title for s in existing_audio_by_idx.values()}
        for stream in ep.internal_audios:
            if stream.language != "und":
                lang = stream.language
            else:
                lang, _ = guess_language_from_hint(stream.title, fallback="und")
            title = self._default_internal_title(stream, lang, used_titles=used_audio_titles)
            if stream.stream_index in existing_audio_by_idx:
                if ep.is_standalone:
                    slot = existing_audio_by_idx[stream.stream_index]
                    own_title = self._default_internal_title(stream, lang)
                    if own_title != slot.title:
                        ep.title_overrides[slot.slot_id] = own_title
                    if lang != slot.language:
                        ep.lang_overrides[slot.slot_id] = lang
                continue
            new_slot = TrackSlot(
                slot_id=f"int_a_{stream.stream_index}",
                kind=MediaKind.AUDIO,
                origin=TrackOrigin.INTERNAL,
                title=title,
                language=lang,
                enabled=True,
                internal_stream_index=stream.stream_index,
                codec=stream.codec,
                source_label=stream.format_summary(),
            )
            self.audio_slots.append(new_slot)
            existing_audio_by_idx[stream.stream_index] = new_slot
            used_audio_titles.add(title)

        existing_sub_by_idx = {
            s.internal_stream_index: s
            for s in self.subtitle_slots
            if s.origin == TrackOrigin.INTERNAL and s.internal_stream_index is not None
        }
        used_sub_titles: set[str] = {s.title for s in existing_sub_by_idx.values()}
        for stream in ep.internal_subs:
            if stream.language != "und":
                lang = stream.language
            else:
                lang, _ = guess_language_from_hint(stream.title, fallback="und")
            title = self._default_internal_title(stream, lang, used_titles=used_sub_titles)
            if stream.stream_index in existing_sub_by_idx:
                if ep.is_standalone:
                    slot = existing_sub_by_idx[stream.stream_index]
                    own_title = self._default_internal_title(stream, lang)
                    if own_title != slot.title:
                        ep.title_overrides[slot.slot_id] = own_title
                    if lang != slot.language:
                        ep.lang_overrides[slot.slot_id] = lang
                continue
            new_slot = TrackSlot(
                slot_id=f"int_s_{stream.stream_index}",
                kind=MediaKind.SUBTITLE,
                origin=TrackOrigin.INTERNAL,
                title=title,
                language=lang,
                enabled=True,
                internal_stream_index=stream.stream_index,
                codec=stream.codec,
                source_label=stream.format_summary(),
            )
            self.subtitle_slots.append(new_slot)
            existing_sub_by_idx[stream.stream_index] = new_slot
            used_sub_titles.add(title)

    @staticmethod
    def _default_internal_title(
        stream: InternalStreamInfo,
        lang: str,
        used_titles: set[str] | None = None,
    ) -> str:
        raw_title = stream.title.strip()
        is_spam = bool(raw_title and _SPAM_STREAM_TITLE_RE.search(raw_title))
        clean_raw = "" if is_spam else raw_title

        is_forced = stream.forced or bool(re.search(r"\bforced\b", clean_raw, re.IGNORECASE))
        is_sdh = stream.hearing_impaired or bool(
            re.search(r"\b(?:sdh|cc|hearing[\s\-]*impaired)\b", clean_raw, re.IGNORECASE)
        )
        is_signs = bool(
            re.search(r"\bsigns?(?:\s*(?:&|and)\s*songs?)?\b", clean_raw, re.IGNORECASE)
        )
        is_comment = stream.comment or bool(
            re.search(r"\bcommentary\b", clean_raw, re.IGNORECASE)
        )

        if lang == "eng":
            base = "English"
        elif lang == "fas":
            base = "Persian Dub" if stream.kind == MediaKind.AUDIO else "Persian"
        elif lang in ISO_TO_LABEL:
            base = ISO_TO_LABEL[lang]
        elif clean_raw:
            base = clean_raw
        else:
            kind_label = "Audio" if stream.kind == MediaKind.AUDIO else "Subtitle"
            base = f"{kind_label} {stream.stream_index + 1}"

        qualifiers: list[str] = []
        if is_comment and "commentary" not in base.lower():
            qualifiers.append("Commentary")
        if is_signs and "sign" not in base.lower():
            qualifiers.append("Signs & Songs")
        if is_forced and "forced" not in base.lower():
            qualifiers.append("Forced")
        if is_sdh and "sdh" not in base.lower():
            qualifiers.append("SDH")

        result = f"{base} ({', '.join(qualifiers)})" if qualifiers else base
        has_distinct_raw = bool(clean_raw) and clean_raw.lower() != base.lower()
        if used_titles and result in used_titles and has_distinct_raw:
            result = f"{base} ({clean_raw})"
        return result

    @staticmethod
    def _bucket_file(
        path: Path,
        videos: list[Path],
        audios: list[Path],
        subs: list[Path],
    ) -> None:
        kind = classify_media_path(path)
        if kind == MediaKind.VIDEO:
            videos.append(path)
        elif kind == MediaKind.AUDIO:
            audios.append(path)
        elif kind == MediaKind.SUBTITLE:
            subs.append(path)

    def _is_ignored_dir(self, directory: Path) -> bool:
        name_lower = directory.name.lower()
        if name_lower.startswith(".") or name_lower in _IGNORED_OUTPUT_DIRS:
            return True
        if self.output_dir is not None:
            try:
                if directory.resolve() == self.output_dir.resolve():
                    return True
            except OSError:
                pass
        return False

    def _scan_sidecar_subdir(
        self,
        subdir: Path,
        audios: list[Path],
        subs: list[Path],
        max_depth: int = 1,
    ) -> None:
        for child in sorted(subdir.iterdir()):
            if child.is_file():
                kind = classify_media_path(child)
                if kind == MediaKind.AUDIO:
                    audios.append(child)
                elif kind == MediaKind.SUBTITLE:
                    subs.append(child)
            elif max_depth > 0 and child.is_dir() and not self._is_ignored_dir(child):
                self._scan_sidecar_subdir(child, audios, subs, max_depth=max_depth - 1)

    def _scan_directory(
        self,
        directory: Path,
        videos: list[Path],
        audios: list[Path],
        subs: list[Path],
        include_sidecars: bool,
        allow_video_subdirs: bool = True,
    ) -> None:
        for child in sorted(directory.iterdir()):
            if child.is_file():
                kind = classify_media_path(child)
                if kind == MediaKind.VIDEO:
                    videos.append(child)
                elif include_sidecars and kind == MediaKind.AUDIO:
                    audios.append(child)
                elif include_sidecars and kind == MediaKind.SUBTITLE:
                    subs.append(child)
            elif child.is_dir() and not self._is_ignored_dir(child):
                if include_sidecars and _is_sidecar_subdir_name(child.name):
                    self._scan_sidecar_subdir(child, audios, subs, max_depth=1)
                elif allow_video_subdirs:
                    has_nested_videos = any(
                        grand.is_file() and classify_media_path(grand) == MediaKind.VIDEO
                        for grand in child.iterdir()
                    )
                    if has_nested_videos:
                        self._scan_directory(
                            child,
                            videos,
                            audios,
                            subs,
                            include_sidecars=include_sidecars,
                            allow_video_subdirs=False,
                        )

    @staticmethod
    def _infer_external_metadata(sample_file: Path, kind: MediaKind) -> tuple[str, str]:
        if kind == MediaKind.SUBTITLE:
            return detect_subtitle_language(sample_file)

        iso, label = guess_language_from_hint(sample_file.stem, fallback="und")
        if label is None:
            iso, label = guess_language_from_hint(sample_file.parent.name, fallback="fas")
        if label is None:
            return ("fas", "Persian Dub") if iso == "fas" else (iso, "External Audio")
        if iso == "fas" and label == "Persian":
            label = "Persian Dub"
        return iso, label

    def _group_external_subtitles(
        self, files: list[Path]
    ) -> dict[tuple[str, str, str], list[Path]]:
        groups: dict[tuple[str, str, str], list[Path]] = defaultdict(list)
        for fpath in files:
            lang, label = detect_subtitle_language(fpath)
            groups[(lang, label, fpath.parent.name)].append(fpath)
        return dict(groups)

    def _group_external_audio(
        self, files: list[Path]
    ) -> dict[tuple[str, str, str], list[Path]]:
        groups: dict[tuple[str, str, str], list[Path]] = defaultdict(list)
        for fpath in files:
            lang, label = self._infer_external_metadata(fpath, MediaKind.AUDIO)
            groups[(lang, label, fpath.parent.name)].append(fpath)
        return dict(groups)
