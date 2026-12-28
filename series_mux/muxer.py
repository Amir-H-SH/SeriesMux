"""Pure FFmpeg command builder and cancellable batch mux runner."""

from __future__ import annotations

import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path

from .media import find_binary, get_subprocess_kwargs
from .models import (
    BatchMuxReport,
    EpisodeItem,
    EpisodeMuxResult,
    MediaKind,
    MuxConfig,
    TrackOrigin,
    TrackSlot,
)
from .parser import format_episode_stem
from .subtitle import convert_subtitle_to_utf8, guess_language_from_hint, normalize_lang_code

_MKV_INCOMPATIBLE_SUB_CODECS: frozenset[str] = frozenset({"mov_text", "tx3g"})

LogCallback = Callable[[str], None]
ProgressCallback = Callable[[int, int, int], None]


def resolve_slot_language(slot: TrackSlot) -> str:
    """Resolve the final ISO 639-2 language code from the slot's language or VLC title."""
    if slot.language and slot.language != "und":
        return normalize_lang_code(slot.language)
    inferred, _ = guess_language_from_hint(slot.title, fallback="und")
    return inferred


def build_ffmpeg_command(
    ffmpeg_bin: str,
    episode: EpisodeItem,
    output_path: Path,
    episode_title: str,
    audio_slots: list[TrackSlot],
    subtitle_slots: list[TrackSlot],
    prepared_external_subs: dict[str, Path],
    strip_global_metadata: bool = True,
) -> list[str]:
    """Construct the deterministic FFmpeg argv list for muxing a single episode."""
    cmd: list[str] = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(episode.video_path),
    ]

    next_input_idx = 1
    ext_audio_inputs: dict[str, int] = {}
    ext_sub_inputs: dict[str, int] = {}

    enabled_audios = [s for s in audio_slots if s.enabled]
    enabled_subs = [s for s in subtitle_slots if s.enabled]

    for slot in enabled_audios:
        if slot.origin == TrackOrigin.EXTERNAL and episode.episode_num in slot.episode_files:
            cmd.extend(["-i", str(slot.episode_files[episode.episode_num])])
            ext_audio_inputs[slot.slot_id] = next_input_idx
            next_input_idx += 1

    for slot in enabled_subs:
        if slot.origin == TrackOrigin.EXTERNAL and slot.slot_id in prepared_external_subs:
            cmd.extend(["-i", str(prepared_external_subs[slot.slot_id])])
            ext_sub_inputs[slot.slot_id] = next_input_idx
            next_input_idx += 1

    if strip_global_metadata:
        cmd.extend(["-map_metadata", "-1"])
    cmd.extend(["-metadata", f"title={episode_title}"])

    cmd.extend(["-map", "0:v:0", "-c:v", "copy", "-metadata:s:v:0", "title="])

    mapped_audio_count = 0
    for slot in enabled_audios:
        lang = resolve_slot_language(slot)
        title = slot.title.strip() or f"Audio {mapped_audio_count + 1}"

        if slot.origin == TrackOrigin.INTERNAL and slot.internal_stream_index is not None:
            if episode.probed and not episode.has_internal_stream(
                MediaKind.AUDIO, slot.internal_stream_index
            ):
                continue
            cmd.extend(["-map", f"0:a:{slot.internal_stream_index}?"])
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
        mapped_audio_count += 1

    mapped_sub_count = 0
    for slot in enabled_subs:
        lang = resolve_slot_language(slot)
        title = slot.title.strip() or f"Subtitle {mapped_sub_count + 1}"
        sub_codec = "copy"

        if slot.origin == TrackOrigin.INTERNAL and slot.internal_stream_index is not None:
            if episode.probed and not episode.has_internal_stream(
                MediaKind.SUBTITLE, slot.internal_stream_index
            ):
                continue
            stream_info = episode.get_internal_stream(MediaKind.SUBTITLE, slot.internal_stream_index)
            if stream_info and stream_info.codec.lower() in _MKV_INCOMPATIBLE_SUB_CODECS:
                sub_codec = "srt"
            cmd.extend(["-map", f"0:s:{slot.internal_stream_index}?"])
        elif slot.origin == TrackOrigin.EXTERNAL and slot.slot_id in ext_sub_inputs:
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
        mapped_sub_count += 1

    if mapped_audio_count > 0:
        cmd.extend(["-disposition:a", "0", "-disposition:a:0", "default"])
    if mapped_sub_count > 0:
        cmd.extend(["-disposition:s", "0", "-disposition:s:0", "default"])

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
    ) -> BatchMuxReport:
        """Mux all episodes sequentially and return a structured `BatchMuxReport`."""
        log = on_log or (lambda _msg: None)
        report = BatchMuxReport()

        config.output_dir.mkdir(parents=True, exist_ok=True)
        sorted_eps = sorted(episodes, key=lambda e: e.episode_num)
        total = len(sorted_eps)
        log(f"[*] Starting batch mux for {total} episode(s) -> '{config.output_dir}'")

        for idx, ep in enumerate(sorted_eps, start=1):
            if cancel_event and cancel_event.is_set():
                report.cancelled = True
                log("[!] Batch mux cancelled by user.")
                break

            result = self._mux_single_episode(ep, config, log, cancel_event)
            report.results.append(result)

            if result.cancelled:
                report.cancelled = True
                log(f"[!] Cancelled while muxing Episode {ep.episode_num:02d}.")
                break

            if on_progress:
                on_progress(idx, total, ep.episode_num)

        if not report.cancelled:
            log(
                f"[DONE] Finished: {report.succeeded_count}/{total} succeeded"
                + (f", {report.failed_count} failed." if report.failed_count else ".")
            )
        return report

    def _mux_single_episode(
        self,
        episode: EpisodeItem,
        config: MuxConfig,
        log: LogCallback,
        cancel_event: threading.Event | None,
    ) -> EpisodeMuxResult:
        stem = format_episode_stem(config.series_name, config.season_num, episode.episode_num)
        out_path = config.output_dir / f"{stem}{config.output_extension}"
        warnings: list[str] = []

        log(f"[*] Muxing Episode {episode.episode_num:02d} -> {out_path.name}")

        with tempfile.TemporaryDirectory(prefix="seriesmux_") as tmp_dir_str:
            tmp_dir = Path(tmp_dir_str)
            prepared_subs: dict[str, Path] = {}

            for slot in config.subtitle_slots:
                if not slot.enabled or slot.origin != TrackOrigin.EXTERNAL:
                    continue
                src_sub = slot.episode_files.get(episode.episode_num)
                if src_sub is None:
                    continue

                ext = src_sub.suffix.lower() or ".srt"
                temp_sub_path = tmp_dir / f"{slot.slot_id}_ep{episode.episode_num}{ext}"
                ok, info = convert_subtitle_to_utf8(src_sub, temp_sub_path)
                if ok:
                    prepared_subs[slot.slot_id] = temp_sub_path
                else:
                    msg = f"Skipped unreadable subtitle '{src_sub.name}': {info}"
                    warnings.append(msg)
                    log(f"  [!] {msg}")

            cmd = build_ffmpeg_command(
                ffmpeg_bin=self.ffmpeg_bin,
                episode=episode,
                output_path=out_path,
                episode_title=stem,
                audio_slots=config.audio_slots,
                subtitle_slots=config.subtitle_slots,
                prepared_external_subs=prepared_subs,
                strip_global_metadata=config.strip_global_metadata,
            )

            try:
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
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
                )

            while proc.poll() is None:
                if cancel_event and cancel_event.is_set():
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
                    self._cleanup_partial_output(out_path)
                    return EpisodeMuxResult(
                        episode_num=episode.episode_num,
                        output_path=None,
                        success=False,
                        warnings=warnings,
                        cancelled=True,
                    )
                time.sleep(0.05)

            _, stderr_text = proc.communicate()
            if proc.returncode != 0:
                err = stderr_text.strip() or f"ffmpeg exited with status {proc.returncode}"
                log(f"  [!] FFmpeg error on Episode {episode.episode_num:02d}: {err}")
                self._cleanup_partial_output(out_path)
                return EpisodeMuxResult(
                    episode_num=episode.episode_num,
                    output_path=None,
                    success=False,
                    error_message=err,
                    warnings=warnings,
                )

        return EpisodeMuxResult(
            episode_num=episode.episode_num,
            output_path=out_path,
            success=True,
            warnings=warnings,
        )

    @staticmethod
    def _cleanup_partial_output(path: Path) -> None:
        try:
            if path.exists():
                path.unlink()
        except OSError:
            pass
