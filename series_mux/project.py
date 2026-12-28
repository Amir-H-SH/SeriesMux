"""Dynamic project state manager supporting folders, multi-file drops, and per-episode overrides."""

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
    SlotMatchCell,
    TrackOrigin,
    TrackSlot,
)
from .parser import (
    classify_media_path,
    extract_episode_num,
    format_episode_stem,
    guess_series_and_season,
)
from .subtitle import detect_subtitle_language, guess_language_from_hint, normalize_lang_code

ProberFn = Callable[[Path], tuple[list[InternalStreamInfo], list[InternalStreamInfo]]]

_SIDECAR_SUBDIR_HINTS: frozenset[str] = frozenset(
    {"subs", "subtitles", "sub", "en_subs", "fa_subs", "dub", "dubs", "dub_audio", "audio"}
)


class SeriesProject:
    """Manages episodes, internal/external track slots, and match previews."""

    def __init__(self, prober: ProberFn | None = None) -> None:
        self._prober: ProberFn = prober or probe_media_streams
        self._slot_counter: int = 0
        self.series_name: str = "Series"
        self.season_num: int = 1
        self.output_dir: Path | None = None
        self.strip_global_metadata: bool = True

        self.episodes: dict[int, EpisodeItem] = {}
        self.audio_slots: list[TrackSlot] = []
        self.subtitle_slots: list[TrackSlot] = []
        self._manual_attachments: set[tuple[str, int]] = set()
        self._metadata_initialized: bool = False

    def clear(self) -> None:
        """Reset all episodes, slots, and inferred metadata."""
        self._slot_counter = 0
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
        """Add any combination of folders and files (videos, audio, subtitles)."""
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
            if ep_num is None:
                report.unmatched_videos.append(vpath)
                report.warnings.append(f"Could not detect episode number for '{vpath.name}'.")
                continue

            item = EpisodeItem(episode_num=ep_num, video_path=vpath)
            try:
                int_audios, int_subs = self._prober(vpath)
                item.internal_audios = int_audios
                item.internal_subs = int_subs
                item.probed = True
            except MediaProbeError as exc:
                report.warnings.append(str(exc))

            if ep_num in self.episodes:
                report.replaced_episodes.append(ep_num)
                report.warnings.append(
                    f"Episode {ep_num:02d} replaced: '{self.episodes[ep_num].video_path.name}' -> '{vpath.name}'."
                )
            else:
                report.added_episodes.append(ep_num)

            self.episodes[ep_num] = item
            self._sync_internal_slots_from_episode(item)

            if not self._metadata_initialized:
                guessed_name, guessed_season = guess_series_and_season(vpath)
                self.series_name = guessed_name
                self.season_num = guessed_season
                if self.output_dir is None:
                    self.output_dir = vpath.parent / "SeriesMux_Output"
                self._metadata_initialized = True

        if audio_files:
            grouped_audio = self._group_external_audio(sorted(set(audio_files)))
            for (lang, label, source_label), files in grouped_audio.items():
                before_ids = {s.slot_id for s in self.audio_slots}
                slot, unmatched = self.add_external_track_source(
                    files,
                    kind=MediaKind.AUDIO,
                    title=label,
                    language=lang,
                    source_label=source_label,
                )
                if slot:
                    if slot.slot_id not in before_ids:
                        report.created_slots.append(slot.slot_id)
                    report.matched_external_count += len(files) - len(unmatched)
                report.unmatched_external_files.extend(unmatched)

        if sub_files:
            grouped_subs = self._group_external_subtitles(sorted(set(sub_files)))
            for (lang, label, source_label), files in grouped_subs.items():
                before_ids = {s.slot_id for s in self.subtitle_slots}
                slot, unmatched = self.add_external_track_source(
                    files,
                    kind=MediaKind.SUBTITLE,
                    title=label,
                    language=lang,
                    source_label=source_label,
                )
                if slot:
                    if slot.slot_id not in before_ids:
                        report.created_slots.append(slot.slot_id)
                    report.matched_external_count += len(files) - len(unmatched)
                report.unmatched_external_files.extend(unmatched)

        return report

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
            ep = extract_episode_num(fpath)
            if ep is not None:
                episode_files[ep] = fpath
            else:
                unmatched.append(fpath)

        slot_list = self._get_slot_list(kind)
        if not force_new_slot and episode_files:
            for existing in slot_list:
                if (
                    existing.origin == TrackOrigin.EXTERNAL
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
        """Attach a single audio or subtitle file directly to `episode_num`."""
        if episode_num not in self.episodes:
            raise KeyError(f"Episode {episode_num} is not in the project.")

        p = Path(file_path).expanduser().resolve()
        kind = classify_media_path(p)
        if kind not in {MediaKind.AUDIO, MediaKind.SUBTITLE}:
            raise ValueError(f"Unsupported track file for episode attachment: '{p.name}'")

        target_slot: TrackSlot | None = None
        if slot_id is not None:
            candidate = self.get_slot(slot_id)
            if candidate is None or candidate.origin != TrackOrigin.EXTERNAL or candidate.kind != kind:
                raise ValueError(f"Invalid external target slot '{slot_id}' for {kind.value}.")
            target_slot = candidate
        else:
            lang, label = self._infer_external_metadata(p, kind)
            slot_list = self._get_slot_list(kind)
            same_lang_slots = [
                s for s in slot_list if s.origin == TrackOrigin.EXTERNAL and s.language == lang
            ]
            missing_slot = next((s for s in same_lang_slots if episode_num not in s.episode_files), None)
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
        return removed

    def reorder_slot(self, kind: MediaKind, from_index: int, to_index: int) -> None:
        """Move a track slot from `from_index` to `to_index`."""
        slots = self._get_slot_list(kind)
        if not (0 <= from_index < len(slots) and 0 <= to_index < len(slots)):
            raise IndexError("Slot index out of range.")
        if from_index == to_index:
            return
        item = slots.pop(from_index)
        slots.insert(to_index, item)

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
                    return True
        return False

    def remove_episode(self, episode_num: int) -> bool:
        """Remove an episode from the batch."""
        return self.episodes.pop(episode_num, None) is not None

    def renumber_episode(self, old_num: int, new_num: int) -> None:
        """Manually reassign an episode's number."""
        if old_num not in self.episodes:
            raise KeyError(f"Episode {old_num} does not exist.")
        if new_num < 0:
            raise ValueError("Episode number must be non-negative.")
        if old_num == new_num:
            return
        if new_num in self.episodes:
            raise ValueError(f"Episode {new_num:02d} already exists in the project.")

        item = self.episodes.pop(old_num)
        item.episode_num = new_num
        self.episodes[new_num] = item

        for slot in (*self.audio_slots, *self.subtitle_slots):
            if (slot.slot_id, old_num) in self._manual_attachments and old_num in slot.episode_files:
                file_path = slot.episode_files.pop(old_num)
                slot.episode_files[new_num] = file_path
                self._manual_attachments.discard((slot.slot_id, old_num))
                self._manual_attachments.add((slot.slot_id, new_num))

    def sorted_episodes(self) -> list[EpisodeItem]:
        """Return all episodes sorted ascending by episode number."""
        return [self.episodes[k] for k in sorted(self.episodes)]

    def get_match_preview(self) -> list[EpisodeMatchRow]:
        """Build the per-episode preview matrix showing matched and missing tracks."""
        rows: list[EpisodeMatchRow] = []
        for ep in self.sorted_episodes():
            stem = format_episode_stem(self.series_name, self.season_num, ep.episode_num)
            audio_cells = [self._evaluate_cell(ep, slot) for slot in self.audio_slots]
            sub_cells = [self._evaluate_cell(ep, slot) for slot in self.subtitle_slots]
            rows.append(
                EpisodeMatchRow(
                    episode_num=ep.episode_num,
                    video_path=ep.video_path,
                    output_filename=f"{stem}.mkv",
                    audio_cells=audio_cells,
                    subtitle_cells=sub_cells,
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

    def _evaluate_cell(self, ep: EpisodeItem, slot: TrackSlot) -> SlotMatchCell:
        if not slot.enabled:
            return SlotMatchCell(
                slot_id=slot.slot_id,
                slot_title=slot.title,
                kind=slot.kind,
                origin=slot.origin,
                status=MatchStatus.DISABLED,
            )

        if slot.origin == TrackOrigin.INTERNAL:
            idx = slot.internal_stream_index or 0
            present = (not ep.probed) or ep.has_internal_stream(slot.kind, idx)
            return SlotMatchCell(
                slot_id=slot.slot_id,
                slot_title=slot.title,
                kind=slot.kind,
                origin=slot.origin,
                status=MatchStatus.MATCHED if present else MatchStatus.MISSING,
            )

        ext_path = slot.episode_files.get(ep.episode_num)
        return SlotMatchCell(
            slot_id=slot.slot_id,
            slot_title=slot.title,
            kind=slot.kind,
            origin=slot.origin,
            status=MatchStatus.MATCHED if ext_path is not None else MatchStatus.MISSING,
            file_path=ext_path,
        )

    def _sync_internal_slots_from_episode(self, ep: EpisodeItem) -> None:
        existing_audio_indices = {
            s.internal_stream_index
            for s in self.audio_slots
            if s.origin == TrackOrigin.INTERNAL and s.internal_stream_index is not None
        }
        for stream in ep.internal_audios:
            if stream.stream_index in existing_audio_indices:
                continue
            lang = stream.language if stream.language != "und" else "eng"
            title = self._default_internal_title(stream, lang)
            self.audio_slots.append(
                TrackSlot(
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
            )

        existing_sub_indices = {
            s.internal_stream_index
            for s in self.subtitle_slots
            if s.origin == TrackOrigin.INTERNAL and s.internal_stream_index is not None
        }
        for stream in ep.internal_subs:
            if stream.stream_index in existing_sub_indices:
                continue
            lang = stream.language if stream.language != "und" else "und"
            title = self._default_internal_title(stream, lang)
            self.subtitle_slots.append(
                TrackSlot(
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
            )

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
