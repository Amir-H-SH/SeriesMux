#!/usr/bin/env python3
"""Build a standalone SeriesMux executable using PyInstaller (with bundled FFmpeg & FFprobe).

Examples:
    # Bundle ffmpeg.exe & ffprobe.exe automatically (auto-detects ffprobe beside ffmpeg)
    python3 scripts/build_exe.py --ffmpeg ./ffmpeg.exe

    # Pass both binaries explicitly
    python3 scripts/build_exe.py --ffmpeg ./tools/ffmpeg.exe --ffprobe ./tools/ffprobe.exe

    # Build without bundling FFmpeg (uses system PATH at runtime)
    python3 scripts/build_exe.py --no-bundle-ffmpeg
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent

# Unused heavy Qt/stdlib modules excluded to keep the standalone executable compact
EXCLUDED_MODULES: tuple[str, ...] = (
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtSql",
    "PySide6.QtPrintSupport",
    "PySide6.QtTest",
    "PySide6.QtXml",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebChannel",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.Qt3DCore",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "tkinter",
)


def resolve_binary(
    explicit_path: Path | None,
    binary_name: str,
    fallback_dir: Path | None = None,
) -> Path | None:
    """Locate a binary from explicit path, sibling directory, project root, or system PATH."""
    exe_name = f"{binary_name}.exe" if os.name == "nt" else binary_name

    if explicit_path is not None:
        resolved = explicit_path.expanduser().resolve()
        if not resolved.is_file():
            raise FileNotFoundError(f"Specified {binary_name} binary not found: {resolved}")
        return resolved

    if fallback_dir is not None:
        for name in (exe_name, binary_name):
            sibling = fallback_dir / name
            if sibling.is_file():
                return sibling.resolve()

    for name in (exe_name, binary_name):
        local = ROOT_DIR / name
        if local.is_file():
            return local.resolve()

    from_path = shutil.which(exe_name) or shutil.which(binary_name)
    return Path(from_path).resolve() if from_path else None


def build_pyinstaller_command(
    *,
    name: str = "SeriesMux",
    entry_script: Path = ROOT_DIR / "main.py",
    ffmpeg_path: Path | None = None,
    ffprobe_path: Path | None = None,
    icon_path: Path | None = None,
    onedir: bool = False,
    console: bool = False,
    clean: bool = True,
) -> list[str]:
    """Construct the deterministic PyInstaller CLI invocation."""
    cmd: list[str] = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--name",
        name,
        "--onedir" if onedir else "--onefile",
        "--console" if console else "--windowed",
        "--hidden-import",
        "series_mux.ui.app",
        "--hidden-import",
        "series_mux.cli",
    ]
    if clean:
        cmd.append("--clean")

    if icon_path is not None:
        cmd.extend(["--icon", str(icon_path)])

    for mod in EXCLUDED_MODULES:
        cmd.extend(["--exclude-module", mod])

    if ffmpeg_path is not None:
        cmd.extend(["--add-binary", f"{ffmpeg_path}{os.pathsep}."])
    if ffprobe_path is not None:
        cmd.extend(["--add-binary", f"{ffprobe_path}{os.pathsep}."])

    cmd.append(str(entry_script))
    return cmd


def compute_sha256(file_path: Path) -> str:
    """Compute lowercase hexadecimal SHA-256 digest for `file_path`."""
    digest = hashlib.sha256()
    with file_path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_sha256sums(
    artifact_path: Path | Sequence[Path],
    output_file: Path | None = None,
) -> tuple[Path, str]:
    """Write standard `sha256sum`-compatible `SHA256SUMS.txt` alongside built artifact(s)."""
    artifacts = [artifact_path] if isinstance(artifact_path, Path) else list(artifact_path)
    if not artifacts:
        raise ValueError("At least one artifact path is required.")
    lines: list[str] = []
    first_checksum = ""
    for idx, path in enumerate(artifacts):
        checksum = compute_sha256(path)
        if idx == 0:
            first_checksum = checksum
        lines.append(f"{checksum}  {path.name}")
    target = output_file or (artifacts[0].parent / "SHA256SUMS.txt")
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target, first_checksum


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build standalone SeriesMux executable with PyInstaller."
    )
    parser.add_argument(
        "--name",
        default="SeriesMux",
        help="Output executable name (default: SeriesMux).",
    )
    parser.add_argument(
        "--ffmpeg",
        type=Path,
        help="Path to ffmpeg / ffmpeg.exe binary to bundle.",
    )
    parser.add_argument(
        "--ffprobe",
        type=Path,
        help="Path to ffprobe / ffprobe.exe binary to bundle.",
    )
    parser.add_argument(
        "--no-bundle-ffmpeg",
        action="store_true",
        help="Skip bundling ffmpeg/ffprobe inside the executable.",
    )
    parser.add_argument(
        "--icon",
        type=Path,
        help="Optional application icon (.ico / .icns).",
    )
    parser.add_argument(
        "--onedir",
        action="store_true",
        help="Build a folder bundle instead of --onefile.",
    )
    parser.add_argument(
        "--console",
        action="store_true",
        help="Keep console window attached (debug/CLI builds).",
    )
    parser.add_argument(
        "--with-cli-exe",
        action="store_true",
        help="Also build a dedicated '<name>-cli' console executable alongside the GUI app.",
    )
    parser.add_argument(
        "--no-clean",
        action="store_true",
        help="Reuse previous PyInstaller build cache.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)

    ffmpeg_bin: Path | None = None
    ffprobe_bin: Path | None = None
    if not args.no_bundle_ffmpeg:
        try:
            ffmpeg_bin = resolve_binary(args.ffmpeg, "ffmpeg")
            sibling_dir = ffmpeg_bin.parent if ffmpeg_bin is not None else None
            ffprobe_bin = resolve_binary(args.ffprobe, "ffprobe", fallback_dir=sibling_dir)
        except FileNotFoundError as exc:
            print(f"[!] {exc}", file=sys.stderr)
            return 2

        if ffmpeg_bin is None or ffprobe_bin is None:
            missing = [
                name
                for name, val in (("ffmpeg", ffmpeg_bin), ("ffprobe", ffprobe_bin))
                if val is None
            ]
            print(
                f"[!] Could not locate {', '.join(missing)} to bundle. "
                "Pass --ffmpeg/--ffprobe paths or use --no-bundle-ffmpeg.",
                file=sys.stderr,
            )
            return 2

    icon_path: Path | None = None
    if args.icon is not None:
        icon_path = args.icon.expanduser().resolve()
        if not icon_path.is_file():
            print(f"[!] Icon file not found: {icon_path}", file=sys.stderr)
            return 2

    targets: list[tuple[str, bool]] = [(args.name, args.console)]
    if args.with_cli_exe and not args.console:
        targets.append((f"{args.name}-cli", True))

    ext = ".exe" if os.name == "nt" else ""
    built_artifacts: list[Path] = []

    for idx, (target_name, use_console) in enumerate(targets):
        cmd = build_pyinstaller_command(
            name=target_name,
            ffmpeg_path=ffmpeg_bin,
            ffprobe_path=ffprobe_bin,
            icon_path=icon_path,
            onedir=args.onedir,
            console=use_console,
            clean=(not args.no_clean) and idx == 0,
        )
        print(f"[*] Building {target_name} executable...")
        if idx == 0 and ffmpeg_bin and ffprobe_bin:
            print(f"    ffmpeg  : {ffmpeg_bin}")
            print(f"    ffprobe : {ffprobe_bin}")
        print(f"    command : {' '.join(cmd)}")

        res = subprocess.run(cmd, cwd=ROOT_DIR, check=False)
        if res.returncode != 0:
            print(f"[!] PyInstaller failed with exit code {res.returncode}.", file=sys.stderr)
            return res.returncode

        if not args.onedir:
            artifact = ROOT_DIR / "dist" / f"{target_name}{ext}"
            if not artifact.is_file():
                print(f"[!] Expected artifact missing: {artifact}", file=sys.stderr)
                return 1
            built_artifacts.append(artifact)

    if not args.onedir and built_artifacts:
        sums_path, checksum = write_sha256sums(built_artifacts)
        for artifact in built_artifacts:
            size_mb = artifact.stat().st_size / (1024 * 1024)
            print(f"[+] Built   : {artifact} ({size_mb:.1f} MB)")
        print(f"[+] SHA-256 : {checksum}")
        print(f"[+] Written : {sums_path}")
    else:
        print(f"[+] Built folder bundle: {ROOT_DIR / 'dist' / args.name}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
