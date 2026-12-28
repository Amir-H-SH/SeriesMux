"""Command-line interface for SeriesMux (supports movies and multi-season TV series)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .media import check_required_binaries
from .models import MatchStatus, MediaKind, ProjectMode, TrackOrigin
from .muxer import BatchMuxRunner
from .project import SeriesProject


def build_arg_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="series-mux",
        description="Lossless MKV muxer and metadata cleaner for movies and TV series.",
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"SeriesMux {__version__}",
    )
    parser.add_argument(
        "--cli",
        action="store_true",
        help="Force headless CLI execution when invoking with only input paths.",
    )
    parser.add_argument(
        "inputs",
        nargs="+",
        help="One or more video files (movies or episodes) or directories containing media.",
    )
    parser.add_argument(
        "-n",
        "--name",
        dest="series_name",
        help="Override auto-detected series name (or single movie output name).",
    )
    parser.add_argument(
        "-s",
        "--season",
        type=int,
        help="Override auto-detected season number (single-season series mode).",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Output directory (defaults to '<video_dir>/SeriesMux_Output').",
    )
    parser.add_argument(
        "--sub",
        action="append",
        default=[],
        metavar="PATH",
        help="Add an external subtitle folder or file (repeatable).",
    )
    parser.add_argument(
        "--dub",
        "--audio",
        dest="audios",
        action="append",
        default=[],
        metavar="PATH",
        help="Add an external audio/dub folder or file (repeatable).",
    )
    parser.add_argument(
        "--no-sidecars",
        action="store_true",
        help="Do not auto-discover sidecar subtitles or audio files inside input folders.",
    )
    parser.add_argument(
        "--drop-internal-subs",
        action="store_true",
        help="Disable embedded subtitle tracks inside input videos (useful to strip ad subs).",
    )
    parser.add_argument(
        "--keep-metadata",
        action="store_true",
        help="Keep existing container metadata instead of stripping it.",
    )
    parser.add_argument(
        "--strip-chapters",
        action="store_true",
        help="Strip embedded container chapters (-map_chapters -1).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show the match preview table without running FFmpeg.",
    )
    return parser


def _print_preview(project: SeriesProject) -> None:
    rows = project.get_match_preview()
    if project.mode == ProjectMode.MOVIE:
        print(f"\nMode   : Movie / Standalone ({len(rows)} video(s))")
    else:
        season_info = (
            "Multi-Season" if project.has_multiple_seasons else f"Season {project.season_num:02d}"
        )
        print(f"\nSeries : {project.series_name} | {season_info}")
        print(f"Items  : {len(rows)}")
    print(f"Output : {project.output_dir}\n")

    for row in rows:
        audio_summary = (
            ", ".join(
                f"{c.slot_title}:{'OK' if c.status == MatchStatus.MATCHED else 'MISSING'}"
                for c in row.audio_cells
                if c.status != MatchStatus.DISABLED
            )
            or "None"
        )
        sub_summary = (
            ", ".join(
                f"{c.slot_title}:{'OK' if c.status == MatchStatus.MATCHED else 'MISSING'}"
                for c in row.subtitle_cells
                if c.status != MatchStatus.DISABLED
            )
            or "None"
        )
        badge = row.display_badge or f"E{row.episode_num:02d}"
        print(
            f"  {badge} -> {row.output_filename} | Audio[{audio_summary}] | Sub[{sub_summary}]"
        )
    print()


def run_cli(argv: list[str] | None = None) -> int:
    """Execute SeriesMux in CLI mode and return a POSIX exit code."""
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    ok_bins, missing = check_required_binaries()
    if not ok_bins and not args.dry_run:
        print(
            f"[!] Missing required binaries: {', '.join(missing)}. "
            "Install FFmpeg or place binaries next to the executable.",
            file=sys.stderr,
        )
        return 2

    project = SeriesProject()
    if args.output is not None:
        project.output_dir = args.output.expanduser().resolve()

    report = project.add_paths(args.inputs, auto_discover_sidecars=not args.no_sidecars)
    for warn in report.warnings:
        print(f"[!] {warn}")

    if not project.episodes:
        print("[!] No valid video files were found.", file=sys.stderr)
        return 1

    if args.series_name:
        if project.mode == ProjectMode.MOVIE and len(project.episodes) == 1:
            only_key = next(iter(project.episodes))
            project.rename_item_output(only_key, args.series_name)
        else:
            project.series_name = args.series_name
    if args.season is not None:
        project.season_num = args.season
    if args.output is not None:
        project.output_dir = args.output.expanduser().resolve()
    if args.keep_metadata:
        project.strip_global_metadata = False
    if args.strip_chapters:
        project.strip_chapters = True

    if args.drop_internal_subs:
        for slot in project.subtitle_slots:
            if slot.origin == TrackOrigin.INTERNAL:
                slot.enabled = False

    if args.audios:
        project.add_external_paths(args.audios, kind=MediaKind.AUDIO)

    if args.sub:
        project.add_external_paths(args.sub, kind=MediaKind.SUBTITLE)

    _print_preview(project)

    if args.dry_run:
        return 0

    config = project.build_mux_config()
    runner = BatchMuxRunner()
    mux_report = runner.run(project.sorted_episodes(), config, on_log=print)
    return 0 if mux_report.failed_count == 0 and not mux_report.cancelled else 1
