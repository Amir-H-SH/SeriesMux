"""Qt background worker threads for non-blocking media probing and FFmpeg batch muxing."""

from __future__ import annotations

import os
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from PySide6.QtCore import QThread, Signal

from ..media import MediaProbeError, probe_media_info
from ..models import EpisodeItem, MediaKind, MuxConfig
from ..muxer import BatchMuxRunner
from ..parser import classify_media_path

_IGNORED_DIRS: frozenset[str] = frozenset({"seriesmux_output", "cleaned_output"})


def collect_candidate_videos(paths: list[Path]) -> list[Path]:
    """Quickly enumerate candidate video files from dropped paths (up to 1 subfolder deep)."""
    videos: list[Path] = []
    for raw in paths:
        p = raw.expanduser().resolve()
        if not p.exists():
            continue
        if p.is_file():
            if classify_media_path(p) == MediaKind.VIDEO:
                videos.append(p)
        elif p.is_dir() and p.name.lower() not in _IGNORED_DIRS:
            for child in sorted(p.iterdir()):
                if child.is_file() and classify_media_path(child) == MediaKind.VIDEO:
                    videos.append(child)
                elif (
                    child.is_dir()
                    and not child.name.startswith(".")
                    and child.name.lower() not in _IGNORED_DIRS
                ):
                    for grand in sorted(child.iterdir()):
                        if grand.is_file() and classify_media_path(grand) == MediaKind.VIDEO:
                            videos.append(grand)
    return sorted(set(videos))


class ProbeWorker(QThread):
    """Probes candidate video files concurrently off the UI thread to prevent GUI freezes."""

    progress_updated = Signal(int, int)  # (completed, total)
    finished_probe = Signal(object, object, object)  # (paths, probe_cache, probe_errors)

    def __init__(
        self,
        paths: list[Path],
        existing_cache: dict[Path, tuple[Any, ...]] | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._paths = list(paths)
        self._existing_cache = dict(existing_cache or {})
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        videos = collect_candidate_videos(self._paths)
        to_probe = [v for v in videos if v not in self._existing_cache]
        cache: dict[Path, tuple[Any, ...]] = dict(self._existing_cache)
        errors: dict[Path, str] = {}

        total = len(to_probe)
        if total == 0:
            self.finished_probe.emit(self._paths, cache, errors)
            return

        max_workers = min(4, max(1, os.cpu_count() or 2), total)
        completed = 0

        def _probe_one(vpath: Path) -> tuple[Path, tuple[Any, ...] | None, str | None]:
            if self._cancel_event.is_set():
                return vpath, None, None
            try:
                details = probe_media_info(vpath)
                return vpath, details, None
            except MediaProbeError as exc:
                return vpath, None, str(exc)

        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = [pool.submit(_probe_one, v) for v in to_probe]
            for fut in as_completed(futures):
                vpath, res, err = fut.result()
                if res is not None:
                    cache[vpath] = res
                elif err is not None:
                    errors[vpath] = err
                completed += 1
                self.progress_updated.emit(completed, total)

        self.finished_probe.emit(self._paths, cache, errors)


class MuxWorker(QThread):
    """Runs FFmpeg batch muxing off the UI thread and emits progress/log signals safely."""

    log_emitted = Signal(str)
    progress_updated = Signal(int, int, int)  # (completed, total, episode_num)
    percent_updated = Signal(int, str)  # (percent_0_to_100, label)
    finished_report = Signal(object)  # BatchMuxReport

    def __init__(
        self,
        episodes: list[EpisodeItem],
        config: MuxConfig,
        ffmpeg_bin: str | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._episodes = episodes
        self._config = config
        self._ffmpeg_bin = ffmpeg_bin
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        """Request immediate cancellation of the active FFmpeg process and remaining batch."""
        self._cancel_event.set()

    def run(self) -> None:
        runner = BatchMuxRunner(ffmpeg_bin=self._ffmpeg_bin)
        report = runner.run(
            episodes=self._episodes,
            config=self._config,
            on_log=self.log_emitted.emit,
            on_progress=self.progress_updated.emit,
            cancel_event=self._cancel_event,
            on_percent=self.percent_updated.emit,
        )
        self.finished_report.emit(report)
