"""Help and About modal dialog for SeriesMux."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..media import check_required_binaries, find_binary
from .theme import ThemeTokens


class HelpAboutDialog(QDialog):
    """Two-tab dialog providing a quick usage guide and application/runtime details."""

    def __init__(self, theme: ThemeTokens, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Help & About — SeriesMux")
        self.setMinimumSize(520, 420)
        self.resize(560, 460)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 12)
        root.setSpacing(10)

        tabs = QTabWidget(self)
        tabs.addTab(self._build_guide_tab(theme), "Quick Guide")
        tabs.addTab(self._build_about_tab(theme), "About")
        root.addWidget(tabs, stretch=1)

        footer = QHBoxLayout()
        footer.addStretch(1)
        close_btn = QPushButton("Close")
        close_btn.setObjectName("PrimaryBtn")
        close_btn.clicked.connect(self.accept)
        footer.addWidget(close_btn)
        root.addLayout(footer)

    def _build_guide_tab(self, t: ThemeTokens) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        html = f"""
        <div style="color:{t.text_primary}; line-height:1.55;">
          <h3 style="margin:0 0 6px 0; font-size:14px;">1. Movies &amp; TV Series (Automatic)</h3>
          <p style="margin:0 0 12px 0; color:{t.text_secondary};">
            Drop a <b>single movie</b>, <b>multiple movies</b>, or a <b>TV season folder</b> anywhere on the window.
            SeriesMux detects whether files belong to a series (<code>S01E01</code>, <code>1x02</code>, <code>Ep04</code>)
            or standalone movies (<code>Inception.2010.1080p.mkv</code>) and adapts output naming automatically.
          </p>

          <h3 style="margin:0 0 6px 0; font-size:14px;">2. Smart Drag &amp; Drop</h3>
          <ul style="margin:0 0 12px 0; padding-left:18px; color:{t.text_secondary};">
            <li><b>Drop onto the window:</b> Auto-discovers sidecar subtitles (<code>.srt</code>, <code>.ass</code>, <code>.vtt</code>) and dubs (<code>.mka</code>, <code>.mp3</code>, <code>.aac</code>), detects languages, and matches them to videos.</li>
            <li><b>Drop directly onto a movie or episode row:</b> Attaches that subtitle or audio track straight to that specific item — even if its filename has no episode number.</li>
          </ul>

          <h3 style="margin:0 0 6px 0; font-size:14px;">3. Track Order, Defaults &amp; Per-Episode Overrides</h3>
          <ul style="margin:0 0 12px 0; padding-left:18px; color:{t.text_secondary};">
            <li>The <b>first checked Audio</b> and <b>first checked Subtitle</b> are marked as <b>Default</b> in VLC and media players.</li>
            <li>In <b>Movie mode</b>, each movie has independent track ordering, titles, languages, and toggles — expand any movie card to drag <code>⋮⋮</code> or click <code>▲/▼</code> without affecting other movies.</li>
            <li>In <b>Series mode</b>, use the top <b>All Episodes (Season Defaults)</b> row to configure order and labels for the whole season, or expand any single episode to attach/detach files or override its checkboxes individually.</li>
          </ul>

          <h3 style="margin:0 0 6px 0; font-size:14px;">4. Lossless &amp; Legacy Subtitle Encoding</h3>
          <p style="margin:0; color:{t.text_secondary};">
            Video and audio tracks are stream-copied with <b>zero re-encoding</b>.
            Legacy Persian (<code>Windows-1256</code>) and UTF-16 subtitles are automatically converted to UTF-8
            in a temporary workspace before muxing into clean <code>.mkv</code> files.
          </p>
        </div>
        """
        lbl = QLabel(html)
        lbl.setWordWrap(True)
        lbl.setTextFormat(Qt.TextFormat.RichText)
        lbl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(lbl)
        layout.addStretch(1)

        scroll.setWidget(content)
        return scroll

    def _build_about_tab(self, t: ThemeTokens) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 18, 18, 16)
        layout.setSpacing(10)

        ok_bins, missing = check_required_binaries()
        if ok_bins:
            ff_status = (
                f"<span style='color:{t.status_ok}; font-weight:600;'>Detected</span><br>"
                f"<span style='color:{t.text_muted}; font-size:11px;'>"
                f"ffmpeg: {find_binary('ffmpeg')}<br>"
                f"ffprobe: {find_binary('ffprobe')}</span>"
            )
        else:
            ff_status = (
                f"<span style='color:{t.status_err}; font-weight:600;'>Missing: {', '.join(missing)}</span><br>"
                f"<span style='color:{t.text_muted}; font-size:11px;'>"
                "Install FFmpeg or place ffmpeg &amp; ffprobe beside the application.</span>"
            )

        html = f"""
        <div style="color:{t.text_primary}; line-height:1.6;">
          <h2 style="margin:0 0 2px 0; font-size:18px;">SeriesMux <span style="font-size:13px; color:{t.text_muted}; font-weight:500;">v{__version__}</span></h2>
          <p style="margin:0 0 14px 0; color:{t.text_secondary};">
            Lossless MKV muxer and metadata cleaner for movies and TV series.
          </p>

          <p style="margin:0 0 8px 0;"><b>Engine Status:</b><br>{ff_status}</p>

          <p style="margin:12px 0 6px 0; color:{t.text_secondary};">
            <b>Author:</b> Amirhossein Shahmohammadi<br>
            <b>License:</b> MIT License (open-source, free to use and modify)<br>
            <b>Source:</b> <a href="https://github.com/Amir-H-SH/SeriesMux" style="color:{t.accent}; text-decoration:none;">github.com/Amir-H-SH/SeriesMux</a>
          </p>
        </div>
        """
        lbl = QLabel(html)
        lbl.setWordWrap(True)
        lbl.setTextFormat(Qt.TextFormat.RichText)
        lbl.setOpenExternalLinks(True)
        lbl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(lbl)
        layout.addStretch(1)
        return page
