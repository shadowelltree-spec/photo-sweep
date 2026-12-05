"""Command-line interface for photo-sweep."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .core import clean, has_opencv, restore, scan

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample-data"


def _fmt_bytes(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{n} B"
        n /= 1024
    return f"{n:.1f} GB"


def _print_report(result, dry_run: bool) -> None:
    print(f"Scanned: {result.root}  ({len(result.files)} image files)")
    print(f"Blur detection: {'OpenCV' if has_opencv() else 'NumPy fallback (opencv not installed)'}")
    print()
    print(f"Exact duplicate groups: {len(result.exact_groups)}")
    for group in result.exact_groups:
        print("  exact duplicates:")
        for p in group:
            print(f"    {p.name}")
    print(f"Near-duplicate groups: {len(result.near_groups)}")
    for group in result.near_groups:
        print("  near-duplicates:")
        for p in group:
            print(f"    {p.name}")
    print(f"Blurry photos: {len(result.blurry)}")
    for p, score in result.blurry:
        print(f"  {p.name}  (Laplacian variance {score:.1f})")
    print(f"Screenshots (heuristic): {len(result.screenshots)}")
    for p, reasons in result.screenshots:
        print(f"  {p.name}  ({'; '.join(reasons)})")
    print(f"Burst groups: {len(result.burst_groups)}")
    for group in result.burst_groups:
        print("  burst:")
        for p in group:
            print(f"    {p.name}")
    print()
    if result.candidates:
        print(f"Candidates to move to trash: {len(result.candidate_files)} file(s), "
              f"{_fmt_bytes(result.bytes_to_free)} would be freed")
        for p in result.candidate_files:
            print(f"  - {p}  [{'; '.join(result.candidates[p])}]")
    else:
        print("No candidates found. Nothing to clean.")
    print()
    if dry_run:
        print("DRY RUN: nothing was moved or deleted. "
              "Run with --clean --yes to move candidates to trash.")
    else:
        print(f"Moved to trash: {len(result.candidate_files)} file(s), "
              f"{_fmt_bytes(result.bytes_to_free)} freed.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="photo-sweep",
        description="Clean up a local photo folder: duplicates, near-duplicates, "
                    "blurry photos, screenshots and bursts. Safe by default: "
                    "dry-run only, moves to trash with a restore manifest, "
                    "never hard-deletes, never uploads anything.",
    )
    parser.add_argument("--path", default=".", help="Photo folder to scan (default: current directory)")
    parser.add_argument("--scan", action="store_true", help="Scan and report (default action)")
    parser.add_argument("--dry-run", action="store_true", help="Only report; move nothing (default)")
    parser.add_argument("--clean", action="store_true",
                        help="Move candidates to trash (requires --yes)")
    parser.add_argument("--yes", action="store_true",
                        help="Confirm the clean operation (required with --clean)")
    parser.add_argument("--restore", metavar="MANIFEST", default=None,
                        help="Restore files listed in a manifest.json created by --clean")
    parser.add_argument("--demo", action="store_true",
                        help="Run a dry-run scan on the bundled sample-data folder")
    parser.add_argument("--threshold", type=int, default=5,
                        help="Hamming-distance threshold for near-duplicates (default: 5)")
    parser.add_argument("--blur-threshold", type=float, default=100.0,
                        help="Laplacian-variance threshold below which a photo counts as blurry (default: 100)")
    parser.add_argument("--burst-seconds", type=int, default=3,
                        help="Photos taken within this many seconds count as one burst (default: 3)")
    parser.add_argument("--version", action="version", version=f"photo-sweep {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.restore:
        manifest = Path(args.restore)
        if not manifest.is_file():
            print(f"error: manifest not found: {manifest}", file=sys.stderr)
            return 2
        count, notes = restore(manifest)
        print(f"Restored {count} file(s) from {manifest}")
        for note in notes:
            print(f"  note: {note}")
        return 0

    if args.demo:
        root = SAMPLE_DIR
        if not root.is_dir() or not any(root.iterdir()):
            print(f"error: sample data not found in {root} -- run tools/make_sample_photos.py first",
                  file=sys.stderr)
            return 2
        print("Demo: scanning bundled sample data (dry run)")
        result = scan(root, args.threshold, args.blur_threshold, args.burst_seconds)
        _print_report(result, dry_run=True)
        return 0

    root = Path(args.path)
    if not root.is_dir():
        print(f"error: not a directory: {root}", file=sys.stderr)
        return 2

    if args.clean:
        if not args.yes:
            print("error: --clean requires --yes (refusing to move files without explicit confirmation)",
                  file=sys.stderr)
            return 2
        result = scan(root, args.threshold, args.blur_threshold, args.burst_seconds)
        _print_report(result, dry_run=False)
        if not result.candidates:
            return 0
        manifest_path = clean(result)
        print(f"Trash folder: {manifest_path.parent}")
        print(f"Restore manifest: {manifest_path}  (keep for 30 days; restore with --restore <manifest>)")
        return 0

    # Default action: scan / dry-run.
    result = scan(root, args.threshold, args.blur_threshold, args.burst_seconds)
    _print_report(result, dry_run=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
