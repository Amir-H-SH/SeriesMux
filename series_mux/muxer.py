"""Pure FFmpeg command builder and deadlock-free cancellable batch mux runner."""

from __future__ import annotations

import re
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path

from .media import MediaProbeError, find_binary, get_subprocess_kwargs, probe_media_info
from .models import (
    BatchMuxReport,
    EpisodeItem,
    EpisodeMuxResult,
    MediaKind,
    MuxConfig,
    TrackOrigin,
    TrackSlot,
)
from .parser import format_episode_stem, format_movie_stem
from .project import resolve_batch_output_stems
from .subtitle import (
    convert_subtitle_to_utf8,
    guess_language_from_hint,
    is_binary_subtitle,
    normalize_lang_code,
    resolve_vobsub_index,
)

_MKV_INCOMPATIBLE_SUB_CODECS: frozenset[str] = frozenset({"mov_text", "tx3g"})
_FORCED_HINT_RE = re.compile(r"(?:^|[\s._\-\[\]()])forced(?:$|[\s._\-\[\]()])", re.IGNORECASE)
_SDH_HINT_RE = re.compile(r"(?:^|[\s._\-\[\]()])(?:sdh|cc)(?:$|[\s._\-\[\]()])", re.IGNORECASE)

LogCallback = Callable[[str], None]
ProgressCallback = Callable[[int, int, int], None]
PercentCallback = Callable[[int, str], None]


def resolve_slot_language(slot: TrackSlot, episode: EpisodeItem | None = None) -> str:
    """Resolve final ISO 639-2 language code from per-item override, slot language, or title."""
    lang = episode.effective_slot_language(slot) if episode is not None else slot.language
    title = episode.effective_slot_title(slot) if episode is not None else slot.title
    if lang and lang != "und":
        return normalize_lang_code(lang)
    inferred, _ = guess_language_from_hint(title, fallback="und")
    return inferred


def resolve_item_stem(episode: EpisodeItem, config: MuxConfig) -> str:
    """Compute the output stem for either a standalone movie or a series episode."""
    if episode.custom_stem:
        return episode.custom_stem
    if episode.is_standalone:
        return format_movie_stem(episode.video_path)
    season = episode.season_num if episode.season_num is not None else config.season_num
    return format_episode_stem(config.series_name, season, episode.episode_num)


def build_ffmpeg_command(
    ffmpeg_bin: str,
    episode: EpisodeItem,
    output_path: Path,
    episode_title: str,
    audio_slots: list[TrackSlot],
    subtitle_slots: list[TrackSlot],
    prepared_external_subs: dict[str, Path],
    strip_global_metadata: bool = True,
    strip_chapters: bool = False,
    enable_progress_pipe: bool = False,
) -> list[str]:
    """Construct the deterministic FFmpeg argv list for muxing a single video item."""
    cmd: list[str] = [
        ffmpeg_bin,
        "-nostdin",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
    ]
    if enable_progress_pipe:
        cmd.extend(["-progress", "pipe:1", "-nostats"])

    if episode.video_path.suffix.lower() == ".avi":
        cmd.extend(["-fflags", "+genpts"])

    cmd.extend(["-i", str(episode.video_path)])

    next_input_idx = 1
    ext_audio_inputs: dict[str, int] = {}
    ext_sub_inputs: dict[str, int] = {}

    ordered_audios = episode.ordered_slots(MediaKind.AUDIO, audio_slots)
    ordered_subs = episode.ordered_slots(MediaKind.SUBTITLE, subtitle_slots)

    enabled_audios = [s for s in ordered_audios if episode.is_slot_enabled(s)]
    enabled_subs = [s for s in ordered_subs if episode.is_slot_enabled(s)]

    item_key = episode.item_key
    for slot in enabled_audios:
        if slot.origin == TrackOrigin.EXTERNAL and item_key in slot.episode_files:
            cmd.extend(["-i", str(slot.episode_files[item_key])])
            ext_audio_inputs[slot.slot_id] = next_input_idx
            next_input_idx += 1

    for slot in enabled_subs:
        if slot.origin == TrackOrigin.EXTERNAL and slot.slot_id in prepared_external_subs:
            cmd.extend(["-i", str(prepared_external_subs[slot.slot_id])])
            ext_sub_inputs[slot.slot_id] = next_input_idx
            next_input_idx += 1

    if strip_global_metadata:
        cmd.extend(["-map_metadata", "-1"])
        if episode.has_attachments:
            cmd.extend(["-map_metadata:s:t", "0:s:t"])
    if strip_chapters:
        cmd.extend(["-map_chapters", "-1"])
    cmd.extend(["-metadata", f"title={episode_title}"])

    # Use 0:V:0 (uppercase V) so attached cover-art JPEGs are never mistaken for the main video
    cmd.extend(["-map", "0:V:0", "-c:v", "copy", "-metadata:s:v:0", "title="])

    mapped_audio_dispositions: list[list[str]] = []
    mapped_audio_count = 0
    for slot in enabled_audios:
        lang = resolve_slot_language(slot, episode)
        title = episode.effective_slot_title(slot).strip() or f"Audio {mapped_audio_count + 1}"
        is_comment = False

        if slot.origin == TrackOrigin.INTERNAL and slot.internal_stream_index is not None:
            if episode.probed and not episode.has_internal_stream(
                MediaKind.AUDIO, slot.internal_stream_index
            ):
                continue
            stream_info = episode.get_internal_stream(
                MediaKind.AUDIO, slot.internal_stream_index
            )
            if stream_info and stream_info.comment:
                is_comment = True
            map_spec = (
                f"0:a:{slot.internal_stream_index}"
                if episode.probed
                else f"0:a:{slot.internal_stream_index}?"
            )
            cmd.extend(["-map", map_spec])
        elif slot.origin == TrackOrigin.EXTERNAL and slot.slot_id in ext_audio_inputs:
            cmd.extend(["-map", f"{ext_audio_inputs[slot.slot_id]}:a:0"])
        else:
            continue

        cmd.extend(
            [
                f"-c:a:{mapped_audio_count}",
                "copy",
                f"-metadata:s:a:{mapped_audio_count}",
                f"language={lang}",
                f"-metadata:s:a:{mapped_audio_count}",
                f"title={title}",
            ]
        )
        disp_flags: list[str] = []
        if mapped_audio_count == 0:
            disp_flags.append("default")
        if is_comment:
            disp_flags.append("comment")
        mapped_audio_dispositions.append(disp_flags)
        mapped_audio_count += 1

    mapped_sub_dispositions: list[list[str]] = []
    mapped_sub_count = 0
    for slot in enabled_subs:
        lang = resolve_slot_language(slot, episode)
        title = episode.effective_slot_title(slot).strip() or f"Subtitle {mapped_sub_count + 1}"
        sub_codec = "copy"
        is_forced = bool(_FORCED_HINT_RE.search(title))
        is_sdh = bool(_SDH_HINT_RE.search(title))

        if slot.origin == TrackOrigin.INTERNAL and slot.internal_stream_index is not None:
            if episode.probed and not episode.has_internal_stream(
                MediaKind.SUBTITLE, slot.internal_stream_index
            ):
                continue
            stream_info = episode.get_internal_stream(
                MediaKind.SUBTITLE, slot.internal_stream_index
            )
            if stream_info:
                if stream_info.codec.lower() in _MKV_INCOMPATIBLE_SUB_CODECS:
                    sub_codec = "srt"
                is_forced = is_forced or stream_info.forced
                is_sdh = is_sdh or stream_info.hearing_impaired
            map_spec = (
                f"0:s:{slot.internal_stream_index}"
                if episode.probed
                else f"0:s:{slot.internal_stream_index}?"
            )
            cmd.extend(["-map", map_spec])
        elif slot.origin == TrackOrigin.EXTERNAL and slot.slot_id in ext_sub_inputs:
            ext_src = slot.episode_files.get(item_key)
            if ext_src is not None:
                is_forced = is_forced or bool(_FORCED_HINT_RE.search(ext_src.stem))
                is_sdh = is_sdh or bool(_SDH_HINT_RE.search(ext_src.stem))
            cmd.extend(["-map", f"{ext_sub_inputs[slot.slot_id]}:s:0"])
        else:
            continue

        cmd.extend(
            [
                f"-c:s:{mapped_sub_count}",
                sub_codec,
                f"-metadata:s:s:{mapped_sub_count}",
                f"language={lang}",
                f"-metadata:s:s:{mapped_sub_count}",
                f"title={title}",
                f"-metadata:s:s:{mapped_sub_count}",
                f"handler_name={title}",
            ]
        )
        sub_flags: list[str] = []
        if mapped_sub_count == 0:
            sub_flags.append("default")
        if is_forced:
            sub_flags.append("forced")
        if is_sdh:
            sub_flags.append("hearing_impaired")
        mapped_sub_dispositions.append(sub_flags)
        mapped_sub_count += 1

    # Preserve embedded MKV font attachments (.ttf / .otf) so styled .ass subtitles render intact
    if episode.has_attachments or not episode.probed:
        cmd.extend(["-map", "0:t?", "-c:t", "copy"])

    if mapped_audio_count > 0:
        cmd.extend(["-disposition:a", "0"])
        for idx, flags in enumerate(mapped_audio_dispositions):
            if flags:
                cmd.extend([f"-disposition:a:{idx}", "+".join(flags)])

    if mapped_sub_count > 0:
        cmd.extend(["-disposition:s", "0"])
        for idx, flags in enumerate(mapped_sub_dispositions):
            if flags:
                cmd.extend([f"-disposition:s:{idx}", "+".join(flags)])

    cmd.append(str(output_path))
    return cmd


class BatchMuxRunner:
    """Executes a batch of FFmpeg mux jobs with isolated temp dirs and clean cancellation."""

    def __init__(self, ffmpeg_bin: str | None = None) -> None:
        self.ffmpeg_bin = ffmpeg_bin or find_binary("ffmpeg")

    def run(
        self,
        episodes: list[EpisodeItem],
        config: MuxConfig,
        on_log: LogCallback | None = None,
        on_progress: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
        on_percent: PercentCallback | None = None,
    ) -> BatchMuxReport:
        """Mux all items sequentially and return a structured `BatchMuxReport`."""
        log = on_log or (lambda _msg: None)
        report = BatchMuxReport()

        config.output_dir.mkdir(parents=True, exist_ok=True)
        sorted_eps = sorted(
            episodes,
            key=lambda e: (
                1 if e.is_standalone else 0,
                e.season_num if e.season_num is not None else config.season_num,
                e.episode_num,
                e.item_key,
            ),
        )
        stems_by_key = resolve_batch_output_stems(
            sorted_eps, config.series_name, config.season_num
        )
        all_source_paths: set[Path] = set()
        for item in sorted_eps:
            try:
                all_source_paths.add(item.video_path.resolve())
            except OSError:
                pass
        written_output_paths: set[Path] = set()

        total = len(sorted_eps)
        item_word = "video(s)" if all(e.is_standalone for e in sorted_eps) else "episode(s)"
        log(f"[*] Starting mux for {total} {item_word} -> '{config.output_dir}'")

        for idx, ep in enumerate(sorted_eps, start=1):
            if cancel_event and cancel_event.is_set():
                report.cancelled = True
                log("[!] Mux job cancelled by user.")
                break

            planned_stem = stems_by_key[ep.item_key]
            result = self._mux_single_episode(
                episode=ep,
                planned_stem=planned_stem,
                item_index=idx,
                total_items=total,
                config=config,
                all_source_paths=all_source_paths,
                written_output_paths=written_output_paths,
                log=log,
                cancel_event=cancel_event,
                on_percent=on_percent,
            )
            report.results.append(result)

            if result.cancelled:
                report.cancelled = True
                label = (
                    ep.video_path.name
                    if ep.is_standalone
                    else f"Episode {ep.episode_num:02d}"
                )
                log(f"[!] Cancelled while muxing {label}.")
                break

            if result.output_path is not None:
                try:
                    written_output_paths.add(result.output_path.resolve())
                except OSError:
                    pass

            if on_progress:
                on_progress(idx, total, ep.episode_num)
            if on_percent and total > 0:
                done_pct = int((idx / total) * 100)
                on_percent(done_pct, f"{idx}/{total} ({done_pct}%)")

        if not report.cancelled:
            suffix = f", {report.failed_count} failed." if report.failed_count else "."
            log(f"[DONE] Finished: {report.succeeded_count}/{total} succeeded{suffix}")
        return report

    def _resolve_safe_output_path(
        self,
        stem: str,
        config: MuxConfig,
        all_source_paths: set[Path],
        written_output_paths: set[Path],
    ) -> Path:
        out_path = config.output_dir / f"{stem}{config.output_extension}"
        try:
            resolved = out_path.resolve()
            if resolved in all_source_paths:
                out_path = config.output_dir / f"{stem}_muxed{config.output_extension}"
                resolved = out_path.resolve()
            counter = 2
            while resolved in all_source_paths or resolved in written_output_paths:
                out_path = config.output_dir / f"{stem} ({counter}){config.output_extension}"
                resolved = out_path.resolve()
                counter += 1
        except OSError:
            pass
        return out_path

    def _mux_single_episode(
        self,
        episode: EpisodeItem,
        planned_stem: str,
        item_index: int,
        total_items: int,
        config: MuxConfig,
        all_source_paths: set[Path],
        written_output_paths: set[Path],
        log: LogCallback,
        cancel_event: threading.Event | None,
        on_percent: PercentCallback | None,
    ) -> EpisodeMuxResult:
        if not episode.probed and episode.video_path.is_file():
            try:
                info = probe_media_info(episode.video_path)
                episode.internal_audios = info.audios
                episode.internal_subs = info.subtitles
                episode.duration_seconds = info.duration_seconds
                episode.has_attachments = info.has_attachments
                episode.probed = True
            except MediaProbeError:
                pass

        out_path = self._resolve_safe_output_path(
            planned_stem, config, all_source_paths, written_output_paths
        )

        warnings: list[str] = []
        if episode.is_standalone:
            label = f"'{episode.video_path.name}'"
        else:
            label = f"Episode {episode.episode_num:02d}"
        log(f"[*] Muxing {label} -> {out_path.name}")

        with tempfile.TemporaryDirectory(prefix="seriesmux_") as tmp_dir_str:
            tmp_dir = Path(tmp_dir_str)
            prepared_subs: dict[str, Path] = {}

            for slot in episode.ordered_slots(MediaKind.SUBTITLE, config.subtitle_slots):
                if not episode.is_slot_enabled(slot) or slot.origin != TrackOrigin.EXTERNAL:
                    continue
                src_sub = slot.episode_files.get(episode.item_key)
                if src_sub is None:
                    continue

                vobsub_idx = resolve_vobsub_index(src_sub)
                if vobsub_idx is not None:
                    prepared_subs[slot.slot_id] = vobsub_idx
                    continue

                if is_binary_subtitle(src_sub):
                    msg = (
                        f"Skipped binary VobSub '{src_sub.name}': "
                        "companion '.idx' file not found."
                    )
                    warnings.append(msg)
                    log(f"  [!] {msg}")
                    continue

                ext = src_sub.suffix.lower() or ".srt"
                temp_sub_path = tmp_dir / f"{slot.slot_id}_item{episode.item_key}{ext}"
                ok, info = convert_subtitle_to_utf8(src_sub, temp_sub_path)
                if ok:
                    prepared_subs[slot.slot_id] = temp_sub_path
                else:
                    msg = f"Skipped unreadable subtitle '{src_sub.name}': {info}"
                    warnings.append(msg)
                    log(f"  [!] {msg}")

            use_progress_pipe = on_percent is not None
            cmd = build_ffmpeg_command(
                ffmpeg_bin=self.ffmpeg_bin,
                episode=episode,
                output_path=out_path,
                episode_title=out_path.stem,
                audio_slots=config.audio_slots,
                subtitle_slots=config.subtitle_slots,
                prepared_external_subs=prepared_subs,
                strip_global_metadata=config.strip_global_metadata,
                strip_chapters=config.strip_chapters,
                enable_progress_pipe=use_progress_pipe,
            )

            try:
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE if use_progress_pipe else subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    **get_subprocess_kwargs(),
                )
            except FileNotFoundError:
                err = f"ffmpeg binary not found ('{self.ffmpeg_bin}')."
                log(f"  [!] {err}")
                return EpisodeMuxResult(
                    episode_num=episode.episode_num,
                    output_path=None,
                    success=False,
                    error_message=err,
                    warnings=warnings,
                    item_key=episode.item_key,
                )
            except OSError as exc:
                err = f"Failed to launch ffmpeg: {exc}"
                log(f"  [!] {err}")
                return EpisodeMuxResult(
                    episode_num=episode.episode_num,
                    output_path=None,
                    success=False,
                    error_message=err,
                    warnings=warnings,
                    item_key=episode.item_key,
                )

            with proc:
                stderr_lines: list[str] = []

                def _drain_stderr() -> None:
                    if proc.stderr is None:
                        return
                    try:
                        for line in proc.stderr:
                            stderr_lines.append(line)
                    except ValueError:
                        pass

                def _drain_progress() -> None:
                    if proc.stdout is None or on_percent is None:
                        return
                    last_pct = -1
                    duration = episode.duration_seconds
                    try:
                        for raw_line in proc.stdout:
                            line = raw_line.strip()
                            if duration > 0 and line.startswith("out_time_us="):
                                raw_val = line.partition("=")[2].strip()
                                try:
                                    elapsed_sec = max(0.0, int(raw_val) / 1_000_000.0)
                                except ValueError:
                                    continue
                                ratio = min(0.99, elapsed_sec / duration)
                                numer = item_index - 1 + ratio
                                overall = int((numer / max(1, total_items)) * 100)
                                if overall > last_pct:
                                    last_pct = overall
                                    on_percent(
                                        overall,
                                        f"{item_index - 1}/{total_items} ({overall}%)",
                                    )
                    except ValueError:
                        pass

                stderr_thread = threading.Thread(target=_drain_stderr, daemon=True)
                stderr_thread.start()

                progress_thread: threading.Thread | None = None
                if use_progress_pipe:
                    progress_thread = threading.Thread(target=_drain_progress, daemon=True)
                    progress_thread.start()

                while proc.poll() is None:
                    if cancel_event and cancel_event.is_set():
                        proc.terminate()
                        try:
                            proc.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                            proc.wait()
                        stderr_thread.join(timeout=1.0)
                        if progress_thread is not None:
                            progress_thread.join(timeout=1.0)
                        self._cleanup_partial_output(out_path)
                        return EpisodeMuxResult(
                            episode_num=episode.episode_num,
                            output_path=None,
                            success=False,
                            warnings=warnings,
                            cancelled=True,
                            item_key=episode.item_key,
                        )
                    time.sleep(0.05)

                stderr_thread.join(timeout=2.0)
                if progress_thread is not None:
                    progress_thread.join(timeout=2.0)
                returncode = proc.returncode

            if returncode != 0:
                stderr_text = "".join(stderr_lines).strip()
                err = stderr_text or f"ffmpeg exited with status {returncode}"
                log(f"  [!] FFmpeg error on {label}: {err}")
                self._cleanup_partial_output(out_path)
                return EpisodeMuxResult(
                    episode_num=episode.episode_num,
                    output_path=None,
                    success=False,
                    error_message=err,
                    warnings=warnings,
                    item_key=episode.item_key,
                )

        return EpisodeMuxResult(
            episode_num=episode.episode_num,
            output_path=out_path,
            success=True,
            warnings=warnings,
            item_key=episode.item_key,
        )

    @staticmethod
    def _cleanup_partial_output(path: Path) -> None:
        try:
            if path.exists():
                path.unlink()
        except OSError:
            pass
