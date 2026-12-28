"""Qt background worker thread bridging SeriesMux BatchMuxRunner to thread-safe signals."""

from __future__ import annotations

import threading

from PySide6.QtCore import QThread, Signal

from ..models import EpisodeItem, MuxConfig
from ..muxer import BatchMuxRunner


class MuxWorker(QThread):
    """Runs FFmpeg batch muxing off the UI thread and emits progress/log signals safely."""

    log_emitted = Signal(str)
    progress_updated = Signal(int, int, int)  # (completed, total, episode_num)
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
        )
        self.finished_report.emit(report)
