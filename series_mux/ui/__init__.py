"""Desktop GUI package for SeriesMux (PySide6)."""

from .app import SeriesMuxWindow, run_gui
from .dialogs import HelpAboutDialog

__all__ = ["HelpAboutDialog", "SeriesMuxWindow", "run_gui"]
