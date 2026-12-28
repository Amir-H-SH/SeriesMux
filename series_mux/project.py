"""Dynamic project state manager supporting movies, TV series, and per-item track controls."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from copy import deepcopy
from pathlib import Path

from .media import MediaProbeError, probe_media_streams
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
    format_episode_stem,
    format_movie_stem,
    guess_series_and_season,
    sanitize_output_stem,
)
from .subtitle import detect_subtitle_language, guess_language_from_hint, normalize_lang_code

ProberFn = Callable[[Path], tuple[list[InternalStreamInfo], list[InternalStreamInfo]]]

_SIDECAR_SUBDIR_HINTS: frozenset[str] = frozenset(
    {"subs", "subtitles", "sub", "en_subs", "fa_subs", "dub", "dubs", "dub_audio", "audio"}
)
_STANDALONE_KEY_BASE = 10_001


class SeriesProject:
    """Manages movies and TV episodes, internal/external track slots, and match previews."""

    def __init__(self, prober: ProberFn | None = None) -> None:
        self._prober: ProberFn = prober or probe_media_streams
        self._slot_counter: int = 0
        self._standalone_counter: int = _STANDALONE_KEY_BASE
        self.series_name: str = "Series"
        self.season_num: int = 1
        self.output_dir: Path | None = None
        self.strip_global_metadata: bool = True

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
    def show_season_master(self) -> bool:
        """Return True when the Season Defaults master row should be displayed (2+ series episodes)."""
        return self.mode == ProjectMode.SERIES and len(self.episodes) > 1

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

        for vpath in sorted(set(video_files)):
            ep_num = extract_episode_num(vpath)
            if ep_num is not None:
                item = EpisodeItem(episode_num=ep_num, video_path=vpath, is_standalone=False)
                self._probe_item(item, report)

                if ep_num in self.episodes:
                    report.replaced_episodes.append(ep_num)
                    report.warnings.append(
                        f"Episode {ep_num:02d} replaced: '{self.episodes[ep_num].video_path.name}' -> '{vpath.name}'."
                    )
                else:
                    report.added_episodes.append(ep_num)

                self.episodes[ep_num] = item
                self._sync_internal_slots_from_episode(item)

                if not self._metadata_initialized or self.series_name == "Series":
                    guessed_name, guessed_season = guess_series_and_season(vpath)
                    self.series_name = guessed_name
                    self.season_num = guessed_season
                    if self.output_dir is None:
                        self.output_dir = vpath.parent / "SeriesMux_Output"
                    self._metadata_initialized = True
            else:
                existing_key = next(
                    (
                        k
                        for k, existing in self.episodes.items()
                        if existing.is_standalone and existing.video_path == vpath
                    ),
                    None,
                )
                item_key = existing_key if existing_key is not None else self._next_standalone_key()
                item = EpisodeItem(
                    episode_num=item_key,
                    video_path=vpath,
                    is_standalone=True,
                    custom_stem=format_movie_stem(vpath),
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
            grouped_subs = self._group_external_subtitles(sorted(set(sub_files)))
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
                series_files.append(fpath)
            else:
                unmatched.append(fpath)

        # Each standalone movie gets its own independent external TrackSlot
        for movie_key, fpath in standalone_files:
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
        # Avoid duplicate slot if the exact same file is already attached to this movie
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
            int_audios, int_subs = self._prober(item.video_path)
            item.internal_audios = int_audios
            item.internal_subs = int_subs
            item.probed = True
        except MediaProbeError as exc:
            report.warnings.append(str(exc))

    def _match_external_file_key(self, fpath: Path) -> int | None:
        """Resolve which episode or standalone movie key an external track file belongs to."""
        ep = extract_episode_num(fpath)
        if ep is not None:
            if ep in self.episodes and not self.episodes[ep].is_standalone:
                return ep
            if self.mode != ProjectMode.MOVIE:
                return ep

        standalones = [it for it in self.episodes.values() if it.is_standalone]
        if len(standalones) == 1:
            return standalones[0].episode_num

        if len(standalones) > 1:
            scored: list[tuple[float, int]] = []
            for movie in standalones:
                score = compute_name_similarity(fpath, movie.video_path)
                if fpath.parent == movie.video_path.parent:
                    score += 0.25
                elif fpath.parent.parent == movie.video_path.parent:
                    score += 0.15
                scored.append((score, movie.episode_num))

            scored.sort(key=lambda pair: pair[0], reverse=True)
            best_score, best_key = scored[0]
            second_score = scored[1][0]
            if best_score >= 0.45 and (best_score - second_score) >= 0.15:
                return best_key

            same_dir = [m for m in standalones if m.video_path.parent == fpath.parent]
            if len(same_dir) == 1:
                return same_dir[0].episode_num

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

        unique_files = sorted(set(collected))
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
                episode_files[key] = fpath
            else:
                unmatched.append(fpath)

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

        target_slot: TrackSlot | None = None
        if slot_id is not None:
            candidate = self.get_slot(slot_id)
            if candidate is None or candidate.origin != TrackOrigin.EXTERNAL or candidate.kind != kind:
                raise ValueError(f"Invalid external target slot '{slot_id}' for {kind.value}.")
            target_slot = candidate
        else:
            lang, label = self._infer_external_metadata(p, kind)
            slot_list = self._get_slot_list(kind)
            if item.is_standalone:
                # Standalone movies always get their own independent external slot (dedup exact file)
                existing_same = next(
                    (
                        s
                        for s in slot_list
                        if s.origin == TrackOrigin.EXTERNAL and s.episode_files.get(episode_num) == p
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
                    s for s in slot_list if s.origin == TrackOrigin.EXTERNAL and s.language == lang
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
        removed = slot.episode_files.pop(episode_num, None) is not None
        self._manual_attachments.discard((slot_id, episode_num))
        if removed and not slot.episode_files and self.mode == ProjectMode.MOVIE:
            self.remove_slot(slot_id)
        return removed

    def set_slot_enabled_all(self, slot_id: str, enabled: bool) -> bool:
        """Toggle a track slot across the entire season and clear per-item overrides for it."""
        slot = self.get_slot(slot_id)
        if slot is None:
            return False
        slot.enabled = enabled
        for item in self.episodes.values():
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
        """Rename a track slot globally across the season and clear per-item title overrides."""
        slot = self.get_slot(slot_id)
        cleaned = new_title.strip()
        if slot is None or not cleaned:
            return False
        slot.title = cleaned
        for item in self.episodes.values():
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
        removed = self.episodes.pop(episode_num, None) is not None
        if removed:
            for slot in list((*self.audio_slots, *self.subtitle_slots)):
                if slot.origin == TrackOrigin.EXTERNAL:
                    slot.episode_files.pop(episode_num, None)
                    self._manual_attachments.discard((slot.slot_id, episode_num))
                    if not slot.episode_files and self.mode == ProjectMode.MOVIE:
                        self.remove_slot(slot.slot_id)
            if not self.episodes:
                self.audio_slots.clear()
                self.subtitle_slots.clear()
                self._manual_attachments.clear()
                self._metadata_initialized = False
        return removed

    def rename_item_output(self, episode_num: int, new_stem: str) -> str:
        """Set a custom output filename stem for an item (empty string resets series episode default)."""
        item = self.episodes.get(episode_num)
        if item is None:
            raise KeyError(f"Item {episode_num} does not exist.")
        trimmed = new_stem.strip()
        if not trimmed and not item.is_standalone:
            item.custom_stem = None
            return format_episode_stem(self.series_name, self.season_num, item.episode_num)
        sanitized = sanitize_output_stem(trimmed, fallback=format_movie_stem(item.video_path))
        item.custom_stem = sanitized
        return sanitized

    def renumber_episode(self, old_num: int, new_num: int) -> None:
        """Manually reassign an episode's number (also converts a standalone movie into an episode)."""
        if old_num not in self.episodes:
            raise KeyError(f"Episode {old_num} does not exist.")
        if new_num < 0:
            raise ValueError("Episode number must be non-negative.")
        if old_num == new_num and not self.episodes[old_num].is_standalone:
            return
        if new_num in self.episodes and new_num != old_num:
            raise ValueError(f"Episode {new_num:02d} already exists in the project.")

        item = self.episodes.pop(old_num)
        was_standalone = item.is_standalone
        item.episode_num = new_num
        item.is_standalone = False
        if was_standalone:
            item.custom_stem = None
        self.episodes[new_num] = item

        for slot in (*self.audio_slots, *self.subtitle_slots):
            should_move = (
                was_standalone or (slot.slot_id, old_num) in self._manual_attachments
            ) and old_num in slot.episode_files
            if should_move:
                file_path = slot.episode_files.pop(old_num)
                slot.episode_files[new_num] = file_path
                if (slot.slot_id, old_num) in self._manual_attachments:
                    self._manual_attachments.discard((slot.slot_id, old_num))
                    self._manual_attachments.add((slot.slot_id, new_num))

    def sorted_episodes(self) -> list[EpisodeItem]:
        """Return all series episodes (ascending) followed by standalone movies (insertion order)."""
        return sorted(
            self.episodes.values(),
            key=lambda e: (1 if e.is_standalone else 0, e.episode_num),
        )

    def get_match_preview(self) -> list[EpisodeMatchRow]:
        """Build the per-item preview matrix showing matched, disabled, and missing tracks."""
        rows: list[EpisodeMatchRow] = []
        items = self.sorted_episodes()
        standalone_count = sum(1 for it in items if it.is_standalone)
        standalone_idx = 0

        for ep in items:
            ordered_audios = ep.ordered_slots(MediaKind.AUDIO, self.audio_slots)
            ordered_subs = ep.ordered_slots(MediaKind.SUBTITLE, self.subtitle_slots)

            if ep.is_standalone:
                standalone_idx += 1
                stem = ep.custom_stem or format_movie_stem(ep.video_path)
                badge = "Movie" if standalone_count == 1 else f"Movie {standalone_idx}"
                audio_cells = self._evaluate_standalone_cells(ep, ordered_audios)
                sub_cells = self._evaluate_standalone_cells(ep, ordered_subs)
            else:
                stem = ep.custom_stem or format_episode_stem(
                    self.series_name, self.season_num, ep.episode_num
                )
                badge = f"E{ep.episode_num:02d}"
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
            elif ep.episode_num in slot.episode_files:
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

        ext_path = slot.episode_files.get(ep.episode_num)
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
        for stream in ep.internal_audios:
            lang = stream.language if stream.language != "und" else "eng"
            title = self._default_internal_title(stream, lang)
            if stream.stream_index in existing_audio_by_idx:
                if ep.is_standalone:
                    slot = existing_audio_by_idx[stream.stream_index]
                    if title != slot.title:
                        ep.title_overrides[slot.slot_id] = title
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

        existing_sub_by_idx = {
            s.internal_stream_index: s
            for s in self.subtitle_slots
            if s.origin == TrackOrigin.INTERNAL and s.internal_stream_index is not None
        }
        for stream in ep.internal_subs:
            lang = stream.language if stream.language != "und" else "und"
            title = self._default_internal_title(stream, lang)
            if stream.stream_index in existing_sub_by_idx:
                if ep.is_standalone:
                    slot = existing_sub_by_idx[stream.stream_index]
                    if title != slot.title:
                        ep.title_overrides[slot.slot_id] = title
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

    @staticmethod
    def _default_internal_title(stream: InternalStreamInfo, lang: str) -> str:
        if lang == "eng":
            return "English"
        if lang == "fas":
            return "Persian Dub" if stream.kind == MediaKind.AUDIO else "Persian"
        if stream.title:
            return stream.title
        kind_label = "Audio" if stream.kind == MediaKind.AUDIO else "Subtitle"
        return f"{kind_label} {stream.stream_index + 1}"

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

    def _scan_directory(
        self,
        directory: Path,
        videos: list[Path],
        audios: list[Path],
        subs: list[Path],
        include_sidecars: bool,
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
            elif include_sidecars and child.is_dir():
                if child.name.lower() in _SIDECAR_SUBDIR_HINTS:
                    for sub_child in sorted(child.iterdir()):
                        if sub_child.is_file():
                            kind = classify_media_path(sub_child)
                            if kind == MediaKind.AUDIO:
                                audios.append(sub_child)
                            elif kind == MediaKind.SUBTITLE:
                                subs.append(sub_child)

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
