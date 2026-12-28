"""Help and About modal dialog for SeriesMux."""

from __future__ import annotations

import html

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
        self.setMinimumSize(520, 440)
        self.resize(560, 480)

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

        body_html = f"""
        <div style="color:{t.text_primary}; line-height:1.55;">
          <h3 style="margin:0 0 6px 0; font-size:14px;">1. Movies &amp; Multi-Season Series</h3>
          <p style="margin:0 0 12px 0; color:{t.text_secondary};">
            Drop a <b>single movie</b>, <b>multiple movies</b>, or <b>one or more TV seasons</b>
            anywhere on the window (or directly onto <code>SeriesMux.exe</code>).
            SeriesMux detects episodes (<code>S01E01</code>, <code>1x02</code>, <code>Ep04</code>)
            and standalone movies (<code>Inception.2010.1080p.mkv</code>) automatically.
          </p>

          <h3 style="margin:0 0 6px 0; font-size:14px;">2. Smart Drag &amp; Drop</h3>
          <ul style="margin:0 0 12px 0; padding-left:18px; color:{t.text_secondary};">
            <li><b>Drop onto the window:</b> Auto-discovers sidecar subtitles
            (<code>.srt</code>, <code>.ass</code>, <code>.vtt</code>, <code>.idx/.sub</code>) and
            dubs (<code>.mka</code>, <code>.mp3</code>, <code>.aac</code>), detects languages, and
            matches them to videos.</li>
            <li><b>Drop directly onto a movie or episode row:</b> Attaches that subtitle or audio
            track straight to that specific item.</li>
          </ul>

          <h3 style="margin:0 0 6px 0; font-size:14px;">
            3. Track Order, Defaults &amp; Per-Episode Overrides
          </h3>
          <ul style="margin:0 0 12px 0; padding-left:18px; color:{t.text_secondary};">
            <li>The <b>first checked Audio</b> and <b>first checked Subtitle</b> are marked as
            <b>Default</b> in VLC and media players.</li>
            <li>In <b>Movie mode</b>, each movie has independent track ordering, titles, languages,
            and toggles — expand any card to drag <code>⋮⋮</code> or click <code>▲/▼</code>.</li>
            <li>In <b>Series mode</b>, use <b>All Episodes (Season Defaults)</b> to configure the
            whole season, or expand any episode to override tracks individually.</li>
          </ul>

          <h3 style="margin:0 0 6px 0; font-size:14px;">
            4. Lossless Copy, Fonts &amp; Persian Subtitle Normalization
          </h3>
          <p style="margin:0; color:{t.text_secondary};">
            Video, audio, and MKV font attachments are copied with <b>zero re-encoding</b>.
            Legacy Persian (<code>Windows-1256</code>) and UTF-16 subtitles are converted to clean
            UTF-8 with standard Persian characters (<code>ک/ی</code>) before muxing.
          </p>
        </div>
        """
        lbl = QLabel(body_html)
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
            ff_path = html.escape(find_binary("ffmpeg"))
            fp_path = html.escape(find_binary("ffprobe"))
            ff_status = (
                f"<span style='color:{t.status_ok}; font-weight:600;'>Detected</span><br>"
                f"<span style='color:{t.text_muted}; font-size:11px;'>"
                f"ffmpeg: {ff_path}<br>"
                f"ffprobe: {fp_path}</span>"
            )
        else:
            missing_escaped = html.escape(", ".join(missing))
            ff_status = (
                f"<span style='color:{t.status_err}; font-weight:600;'>"
                f"Missing: {missing_escaped}</span><br>"
                f"<span style='color:{t.text_muted}; font-size:11px;'>"
                "Install FFmpeg or place ffmpeg &amp; ffprobe beside the application.</span>"
            )

        repo_url = "https://github.com/Amir-H-SH/SeriesMux"
        ffmpeg_legal_url = "https://ffmpeg.org/legal.html"
        about_html = f"""
        <div style="color:{t.text_primary}; line-height:1.6;">
          <h2 style="margin:0 0 2px 0; font-size:18px;">
            SeriesMux
            <span style="font-size:13px; color:{t.text_muted}; font-weight:500;">
              v{html.escape(__version__)}
            </span>
          </h2>
          <p style="margin:0 0 12px 0; color:{t.text_secondary};">
            Lossless MKV muxer and metadata cleaner for movies and TV series.
          </p>

          <p style="margin:0 0 8px 0;"><b>Engine Status:</b><br>{ff_status}</p>

          <p style="margin:10px 0 6px 0; color:{t.text_secondary};">
            <b>Author:</b> Amirhossein Shahmohammadi<br>
            <b>App License:</b> MIT License<br>
            <b>Source:</b>
            <a href="{repo_url}" style="color:{t.accent}; text-decoration:none;">
              github.com/Amir-H-SH/SeriesMux
            </a>
          </p>

          <p style="margin:8px 0 0 0; font-size:11.5px; color:{t.text_muted};">
            <b>Third-Party Notice:</b> SeriesMux invokes <b>FFmpeg / FFprobe</b> as external
            binaries. Standalone Windows releases bundle unmodified FFmpeg builds licensed under
            GPLv3 / LGPL — see
            <a href="{ffmpeg_legal_url}" style="color:{t.accent}; text-decoration:none;">
              ffmpeg.org/legal.html
            </a>.
          </p>
        </div>
        """
        lbl = QLabel(about_html)
        lbl.setWordWrap(True)
        lbl.setTextFormat(Qt.TextFormat.RichText)
        lbl.setOpenExternalLinks(True)
        lbl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(lbl)
        layout.addStretch(1)
        return page
