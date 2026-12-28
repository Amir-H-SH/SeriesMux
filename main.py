"""Unified entry point for SeriesMux (GUI by default or on dropped paths, CLI with flags)."""

from __future__ import annotations

import ctypes
import io
import os
import sys
from pathlib import Path


def _ensure_console_streams() -> None:
    """Attach to parent Windows console when available and ensure stdout/stderr are non-None."""
    if sys.platform == "win32" and (sys.stdout is None or sys.stderr is None):
        try:
            attached = bool(ctypes.windll.kernel32.AttachConsole(-1))
        except Exception:
            attached = False
        if attached:
            if sys.stdout is None:
                try:
                    sys.stdout = open(  # noqa: SIM115
                        "CONOUT$", "w", encoding="utf-8", errors="replace"
                    )
                except OSError:
                    pass
            if sys.stderr is None:
                try:
                    sys.stderr = open(  # noqa: SIM115
                        "CONOUT$", "w", encoding="utf-8", errors="replace"
                    )
                except OSError:
                    pass

    if sys.stdout is None:
        try:
            sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
        except OSError:
            sys.stdout = io.StringIO()
    if sys.stderr is None:
        try:
            sys.stderr = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
        except OSError:
            sys.stderr = io.StringIO()


def classify_launch_args(args: list[str]) -> tuple[str, list[str]]:
    """Determine launch mode (`'gui'` or `'cli'`) and normalized payload args.

    - No arguments -> `('gui', [])`
    - `--gui [PATHS...]` -> `('gui', [PATHS...])`
    - Any CLI flag (`-h`, `--dry-run`, `--cli`, `-o`, `--sub`, ...) -> `('cli', args)`
    - Bare file/folder paths only (e.g. drag-and-drop onto `SeriesMux.exe`) -> `('gui', args)`
    """
    if not args:
        return "gui", []
    if "--gui" in args:
        cleaned = [a for a in args if a != "--gui"]
        return "gui", cleaned
    if any(a.startswith("-") for a in args):
        return "cli", args
    return "gui", args


def main(argv: list[str] | None = None) -> int:
    _ensure_console_streams()
    args = sys.argv[1:] if argv is None else list(argv)
    mode, payload = classify_launch_args(args)

    if mode == "gui":
        try:
            from series_mux.ui.app import run_gui
        except ImportError as exc:
            if payload:
                from series_mux.cli import run_cli

                return run_cli(payload)
            print(
                f"GUI is not available or PySide6 is not installed ({exc}).\n"
                "Run with --help or --cli to use the command-line interface.",
                file=sys.stderr,
            )
            return 1
        initial_paths = [Path(p) for p in payload] if payload else None
        return run_gui(initial_paths=initial_paths)

    from series_mux.cli import run_cli

    return run_cli(payload)


if __name__ == "__main__":
    raise SystemExit(main())
