"""Unified entry point for SeriesMux (launches GUI when no args, CLI otherwise)."""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args:
        try:
            from series_mux.ui.app import run_gui
        except ImportError as exc:
            print(
                f"GUI is not available yet or PySide6 is not installed ({exc}).\n"
                "Run with --help to use the command-line interface.",
                file=sys.stderr,
            )
            return 1
        return run_gui()

    from series_mux.cli import run_cli

    return run_cli(args)


if __name__ == "__main__":
    raise SystemExit(main())
