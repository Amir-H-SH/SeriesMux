"""Neutral Native Light & Dark themes (QPalette + QSS) and platform helpers for SeriesMux."""

from __future__ import annotations

import ctypes
import sys
from dataclasses import dataclass

from PySide6.QtGui import QColor, QPalette


@dataclass(frozen=True)
class ThemeTokens:
    """Design tokens for a restrained, native desktop palette."""

    name: str
    is_dark: bool
    bg_window: str
    bg_surface: str
    bg_elevated: str
    bg_hover: str
    bg_input: str
    bg_master: str
    bg_log: str
    border: str
    border_subtle: str
    text_primary: str
    text_secondary: str
    text_muted: str
    accent: str
    accent_hover: str
    accent_text: str
    accent_soft_bg: str
    accent_soft_fg: str
    status_ok: str
    status_warn: str
    status_err: str
    tag_bg: str
    tag_fg: str
    danger_bg: str
    danger_border: str
    danger_fg: str
    scrollbar_handle: str
    scrollbar_hover: str


DARK_THEME = ThemeTokens(
    name="dark",
    is_dark=True,
    bg_window="#1c1c1e",
    bg_surface="#242426",
    bg_elevated="#2c2c2f",
    bg_hover="#343438",
    bg_input="#18181a",
    bg_master="#26282c",
    bg_log="#161618",
    border="#36363a",
    border_subtle="#2d2d31",
    text_primary="#ececef",
    text_secondary="#a0a0a8",
    text_muted="#76767f",
    accent="#3584e4",
    accent_hover="#2b74cf",
    accent_text="#ffffff",
    accent_soft_bg="rgba(53, 132, 228, 0.16)",
    accent_soft_fg="#7cb7fa",
    status_ok="#6ec07e",
    status_warn="#d9a04b",
    status_err="#e06c6c",
    tag_bg="rgba(255, 255, 255, 0.07)",
    tag_fg="#b8b8c0",
    danger_bg="rgba(224, 108, 108, 0.12)",
    danger_border="rgba(224, 108, 108, 0.35)",
    danger_fg="#e58080",
    scrollbar_handle="#434349",
    scrollbar_hover="#585860",
)

LIGHT_THEME = ThemeTokens(
    name="light",
    is_dark=False,
    bg_window="#f3f3f5",
    bg_surface="#ffffff",
    bg_elevated="#f7f7f9",
    bg_hover="#ebebf0",
    bg_input="#ffffff",
    bg_master="#f0f3f8",
    bg_log="#fafafa",
    border="#d8d8df",
    border_subtle="#e8e8ee",
    text_primary="#1c1c1e",
    text_secondary="#585860",
    text_muted="#82828c",
    accent="#1c71d8",
    accent_hover="#155db5",
    accent_text="#ffffff",
    accent_soft_bg="rgba(28, 113, 216, 0.12)",
    accent_soft_fg="#1c71d8",
    status_ok="#257a3e",
    status_warn="#a66310",
    status_err="#c0392b",
    tag_bg="rgba(0, 0, 0, 0.055)",
    tag_fg="#4a4a52",
    danger_bg="rgba(192, 57, 43, 0.08)",
    danger_border="rgba(192, 57, 43, 0.30)",
    danger_fg="#c0392b",
    scrollbar_handle="#c4c4cc",
    scrollbar_hover="#a4a4ae",
)


def get_theme(name: str) -> ThemeTokens:
    """Return `LIGHT_THEME` or `DARK_THEME` by name (defaults to dark)."""
    return LIGHT_THEME if name.lower() == "light" else DARK_THEME


def build_palette(theme: ThemeTokens) -> QPalette:
    """Build a native Qt Fusion QPalette matching `theme` so checkmarks and dialogs render crisply."""
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor(theme.bg_window))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(theme.text_primary))
    pal.setColor(QPalette.ColorRole.Base, QColor(theme.bg_input))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor(theme.bg_elevated))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor(theme.bg_elevated))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor(theme.text_primary))
    pal.setColor(QPalette.ColorRole.Text, QColor(theme.text_primary))
    pal.setColor(QPalette.ColorRole.Button, QColor(theme.bg_elevated))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(theme.text_primary))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(theme.accent))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor(theme.accent_text))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(theme.text_muted))
    pal.setColor(QPalette.ColorRole.Mid, QColor(theme.border))
    return pal


def build_stylesheet(t: ThemeTokens) -> str:
    """Generate the minimalist QSS stylesheet from `ThemeTokens`."""
    return f"""
QMainWindow, QDialog {{
    background-color: {t.bg_window};
    color: {t.text_primary};
    font-family: "Inter", "Segoe UI", "Ubuntu", "Cantarell", sans-serif;
    font-size: 13px;
}}

QWidget {{
    color: {t.text_primary};
}}

QFrame#TopBar {{
    background-color: {t.bg_surface};
    border-bottom: 1px solid {t.border};
}}

QFrame#ActionStrip {{
    background-color: {t.bg_window};
    border-bottom: 1px solid {t.border_subtle};
}}

QFrame#BottomBar {{
    background-color: {t.bg_surface};
    border-top: 1px solid {t.border};
}}

QFrame#VDivider {{
    background-color: {t.border};
    max-width: 1px;
    min-width: 1px;
    margin-top: 4px;
    margin-bottom: 4px;
}}

QFrame#HDivider {{
    background-color: {t.border_subtle};
    max-height: 1px;
    min-height: 1px;
}}

QFrame#DropZone {{
    background-color: {t.bg_surface};
    border: 1.5px dashed {t.border};
    border-radius: 10px;
}}

QFrame#DropZone[dragActive="true"] {{
    border: 1.5px dashed {t.accent};
    background-color: {t.bg_master};
}}

QFrame#MasterCard {{
    background-color: {t.bg_master};
    border: 1px solid {t.border};
    border-left: 3px solid {t.accent};
    border-radius: 8px;
}}

QFrame#MasterCard[dragActive="true"] {{
    border: 1.5px solid {t.accent};
    border-left: 3px solid {t.accent};
}}

QFrame#ItemCard {{
    background-color: {t.bg_surface};
    border: 1px solid {t.border};
    border-radius: 8px;
}}

QFrame#ItemCard[dragActive="true"] {{
    border: 1.5px solid {t.accent};
    background-color: {t.bg_master};
}}

QFrame#CardHeader {{
    background-color: transparent;
    border-radius: 7px;
}}

QFrame#CardHeader:hover {{
    background-color: {t.bg_hover};
}}

QFrame#TrackRow {{
    background-color: {t.bg_elevated};
    border: 1px solid {t.border_subtle};
    border-radius: 6px;
}}

QFrame#TrackRow:hover {{
    border-color: {t.border};
}}

QFrame#TrackRow[disabledTrack="true"] {{
    background-color: {t.bg_window};
    border-color: {t.border_subtle};
}}

QLabel#AppTitle {{
    font-size: 15px;
    font-weight: 700;
    letter-spacing: -0.2px;
    color: {t.text_primary};
}}

QLabel#SubtleSummary {{
    color: {t.text_secondary};
    font-size: 12px;
}}

QLabel#MutedText {{
    color: {t.text_muted};
    font-size: 12px;
}}

QLabel#GroupMicroLabel {{
    color: {t.text_muted};
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.9px;
    padding-top: 2px;
}}

QLabel#CardTitle {{
    font-size: 13px;
    font-weight: 600;
    color: {t.text_primary};
}}

QLabel#Chevron {{
    color: {t.text_muted};
    font-size: 12px;
    font-weight: 700;
}}

QLabel#ItemBadge {{
    background-color: {t.tag_bg};
    color: {t.tag_fg};
    border-radius: 4px;
    padding: 2px 7px;
    font-size: 11px;
    font-weight: 700;
}}

QLabel#KindBadge {{
    background-color: {t.tag_bg};
    color: {t.tag_fg};
    border-radius: 4px;
    padding: 2px 6px;
    font-size: 10px;
    font-weight: 700;
}}

QLabel#DefaultBadge {{
    background-color: {t.accent_soft_bg};
    color: {t.accent_soft_fg};
    border-radius: 4px;
    padding: 2px 6px;
    font-size: 10px;
    font-weight: 700;
}}

QLabel#OverrideBadge {{
    background-color: {t.tag_bg};
    color: {t.status_warn};
    border-radius: 4px;
    padding: 1px 5px;
    font-size: 10px;
    font-weight: 600;
}}

QLabel#OrderBadge {{
    color: {t.text_muted};
    font-size: 11px;
    font-weight: 600;
}}

QLabel#DragHandle {{
    color: {t.text_muted};
    font-size: 13px;
    padding: 0px 3px;
}}

QLabel[status="ok"] {{
    color: {t.status_ok};
    font-size: 12px;
    font-weight: 600;
}}

QLabel[status="warn"] {{
    color: {t.status_warn};
    font-size: 12px;
    font-weight: 600;
}}

QLabel[status="error"] {{
    color: {t.status_err};
    font-size: 12px;
    font-weight: 600;
}}

QLabel[status="muted"] {{
    color: {t.text_muted};
    font-size: 12px;
}}

QPushButton {{
    background-color: {t.bg_elevated};
    color: {t.text_primary};
    border: 1px solid {t.border};
    border-radius: 6px;
    padding: 5px 11px;
    font-weight: 500;
}}

QPushButton:hover {{
    background-color: {t.bg_hover};
}}

QPushButton:pressed {{
    background-color: {t.bg_surface};
}}

QPushButton:disabled {{
    color: {t.text_muted};
    background-color: {t.bg_window};
    border-color: {t.border_subtle};
}}

QPushButton#PrimaryBtn {{
    background-color: {t.accent};
    color: {t.accent_text};
    border: 1px solid {t.accent};
    padding: 7px 18px;
    font-size: 13px;
    font-weight: 600;
}}

QPushButton#PrimaryBtn:hover {{
    background-color: {t.accent_hover};
    border-color: {t.accent_hover};
}}

QPushButton#PrimaryBtn:disabled {{
    background-color: {t.bg_elevated};
    color: {t.text_muted};
    border-color: {t.border_subtle};
}}

QPushButton#DangerBtn {{
    background-color: {t.danger_bg};
    color: {t.danger_fg};
    border: 1px solid {t.danger_border};
}}

QPushButton#DangerBtn:hover {{
    background-color: {t.status_err};
    color: #ffffff;
    border-color: {t.status_err};
}}

QPushButton#GhostBtn {{
    background-color: transparent;
    color: {t.text_secondary};
    border: 1px solid transparent;
    padding: 4px 8px;
    font-size: 12px;
}}

QPushButton#GhostBtn:hover {{
    background-color: {t.bg_hover};
    color: {t.text_primary};
    border-color: {t.border_subtle};
}}

QPushButton#ToolBtn {{
    background-color: transparent;
    color: {t.text_secondary};
    border: 1px solid {t.border_subtle};
    border-radius: 6px;
    padding: 5px 9px;
    font-size: 12px;
    font-weight: 500;
}}

QPushButton#ToolBtn:hover {{
    background-color: {t.bg_hover};
    color: {t.text_primary};
    border-color: {t.border};
}}

QPushButton#IconBtn {{
    background-color: transparent;
    color: {t.text_secondary};
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 2px 5px;
    min-width: 22px;
    max-width: 26px;
    min-height: 22px;
    font-size: 11px;
}}

QPushButton#IconBtn:hover {{
    background-color: {t.bg_hover};
    color: {t.text_primary};
    border-color: {t.border};
}}

QPushButton#IconBtn:disabled {{
    color: {t.border};
    background-color: transparent;
    border-color: transparent;
}}

QLineEdit, QSpinBox {{
    background-color: {t.bg_input};
    color: {t.text_primary};
    border: 1px solid {t.border};
    border-radius: 5px;
    padding: 4px 8px;
    selection-background-color: {t.accent};
    selection-color: {t.accent_text};
}}

QLineEdit:focus, QSpinBox:focus {{
    border-color: {t.accent};
}}

QLineEdit:read-only {{
    color: {t.text_secondary};
    background-color: {t.bg_elevated};
}}

QScrollArea {{
    border: none;
    background-color: transparent;
}}

QWidget#ScrollContainer {{
    background-color: {t.bg_window};
}}

QPlainTextEdit#LogBox {{
    background-color: {t.bg_log};
    color: {t.text_secondary};
    border: 1px solid {t.border};
    border-radius: 6px;
    font-family: "JetBrains Mono", "Cascadia Code", "Ubuntu Mono", "Consolas", monospace;
    font-size: 11.5px;
    padding: 6px;
}}

QProgressBar {{
    background-color: {t.bg_elevated};
    border: 1px solid {t.border};
    border-radius: 5px;
    text-align: center;
    font-size: 11px;
    font-weight: 600;
    color: {t.text_primary};
    min-height: 16px;
    max-height: 18px;
}}

QProgressBar::chunk {{
    background-color: {t.accent};
    border-radius: 4px;
}}

QMenu {{
    background-color: {t.bg_surface};
    color: {t.text_primary};
    border: 1px solid {t.border};
    border-radius: 6px;
    padding: 4px;
}}

QMenu::item {{
    padding: 6px 16px;
    border-radius: 4px;
}}

QMenu::item:selected {{
    background-color: {t.accent};
    color: {t.accent_text};
}}

QMenu::separator {{
    height: 1px;
    background-color: {t.border_subtle};
    margin: 4px 6px;
}}

QTabWidget::pane {{
    border: 1px solid {t.border};
    border-radius: 6px;
    background-color: {t.bg_surface};
    top: -1px;
}}

QTabBar::tab {{
    background-color: {t.bg_elevated};
    color: {t.text_secondary};
    border: 1px solid {t.border};
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    padding: 6px 16px;
    margin-right: 3px;
    font-weight: 500;
}}

QTabBar::tab:selected {{
    background-color: {t.bg_surface};
    color: {t.text_primary};
    font-weight: 600;
}}

QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px;
}}

QScrollBar::handle:vertical {{
    background: {t.scrollbar_handle};
    border-radius: 4px;
    min-height: 28px;
}}

QScrollBar::handle:vertical:hover {{
    background: {t.scrollbar_hover};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
"""


def apply_windows_dark_titlebar(window_id: int, dark: bool = True) -> None:
    """Sync the native Windows 10/11 title bar with the active Light/Dark theme."""
    if sys.platform != "win32":
        return
    try:
        dwmwa_use_immersive_dark_mode = 20
        value = ctypes.c_int(1 if dark else 0)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(window_id),
            ctypes.c_uint(dwmwa_use_immersive_dark_mode),
            ctypes.byref(value),
            ctypes.sizeof(value),
        )
    except Exception:
        pass
