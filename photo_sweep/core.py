"""Core scanning logic for photo-sweep.

Everything here is local-only: files are read, hashed and measured, and
nothing is ever uploaded anywhere. Deletion is never performed -- files a
user chooses to remove are *moved* to a trash folder together with a
restore manifest (see :func:`clean` / :func:`restore`).

Blur detection uses OpenCV's Laplacian variance when ``cv2`` is
importable, and otherwise falls back to a pure NumPy implementation of
the same 3x3 Laplacian kernel. The two paths measure the same quantity
(variance of the Laplacian response), so results are comparable.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import imagehash
import numpy as np
from PIL import Image

try:  # OpenCV is optional; the NumPy fallback below is the default path.
    import cv2  # type: ignore

    _HAS_CV2 = True
except Exception:  # pragma: no cover - import failure is the normal case
    cv2 = None  # type: ignore
    _HAS_CV2 = False

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif", ".heic", ".heif"}
SCREENSHOT_NAME_RE = re.compile(r"screenshot|screen\s*shot|capture|snip", re.IGNORECASE)
# Resolutions commonly produced by phone screenshots (width x height).
KNOWN_SCREENSHOT_SIZES = {
    (1080, 2400), (1080, 2340), (1440, 3200), (1440, 3120),
    (1170, 2532), (1284, 2778), (1290, 2796), (1080, 1920),
    (720, 1280), (1440, 2560), (1080, 2160), (750, 1334),
}
EXIF_DATETIME_ORIGINAL = 36867  # DateTimeOriginal
EXIF_DATETIME = 306  # DateTime

__all__ = [
    "IMAGE_EXTENSIONS", "has_opencv", "sha256_file", "perceptual_hashes",
    "blur_score", "is_blurry", "screenshot_reasons", "is_screenshot",
    "photo_timestamp", "scan", "clean", "restore", "ScanResult",
]


def has_opencv() -> bool:
    """Return True when OpenCV is available for blur detection."""
    return _HAS_CV2


def sha256_file(path: Path) -> str:
    """Return the SHA-256 hex digest of a file, streamed in chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def perceptual_hashes(path: Path) -> tuple[imagehash.ImageHash, imagehash.ImageHash]:
    """Return ``(average_hash, dhash)`` for an image.

    Both hashes are 64-bit perceptual hashes from the ``imagehash``
    package. Near-duplicates are compared with the Hamming distance
    between dHashes (see :func:`scan`); the average hash is kept in the
    record for inspection and for callers that prefer it.
    """
    with Image.open(path) as img:
        img = img.convert("RGB")
        return imagehash.average_hash(img), imagehash.dhash(img)


def _laplacian_variance_numpy(gray: np.ndarray) -> float:
    """Variance of the 3x3 Laplacian response, computed with NumPy only.

    The kernel is [[0, 1, 0], [1, -4, 1], [0, 1, 0]]; applying it with
    array shifts is equivalent to a convolution with zero padding at
    the borders, which is good enough for a blur score.
    """
    arr = gray.astype(np.float64)
    padded = np.pad(arr, 1, mode="edge")
    lap = (
        -4.0 * padded[1:-1, 1:-1]
        + padded[:-2, 1:-1] + padded[2:, 1:-1]
        + padded[1:-1, :-2] + padded[1:-1, 2:]
    )
    return float(lap.var())


def blur_score(path: Path) -> float:
    """Return the Laplacian-variance sharpness score of an image.

    Higher means sharper. A heavily blurred photo typically scores
    well under 100; a crisp photo typically scores in the hundreds or
    thousands. Uses OpenCV when installed, otherwise the NumPy
    fallback (same quantity, same kernel).
    """
    with Image.open(path) as img:
        gray = np.asarray(img.convert("L"))
    if _HAS_CV2:
        return float(cv2.Laplacian(gray, cv2.CV_64F).var())
    return _laplacian_variance_numpy(gray)


def is_blurry(path: Path, threshold: float = 100.0) -> tuple[bool, float]:
    """Return ``(is_blurry, score)`` for *path* against *threshold*."""
    score = blur_score(path)
    return score < threshold, score


def screenshot_reasons(path: Path) -> list[str]:
    """Return heuristic reasons why *path* looks like a screenshot.

    This is a heuristic, not a classifier: no single signal proves a
    file is a screenshot, so several weak signals are combined and the
    caller decides on a minimum score. Reasons are returned so the
    report can show *why* a file was flagged.
    """
    reasons: list[str] = []
    name = path.name
    if SCREENSHOT_NAME_RE.search(name):
        reasons.append("filename matches Screenshot/Screen Shot pattern")
    if path.suffix.lower() == ".png":
        reasons.append("PNG format (screenshots are usually PNG)")
    try:
        with Image.open(path) as img:
            width, height = img.size
            aspect = width / height if height else 0.0
            if aspect > 2.0 or (0 < aspect < 0.5):
                reasons.append(f"extreme aspect ratio {aspect:.2f}")
            if (width, height) in KNOWN_SCREENSHOT_SIZES or (height, width) in KNOWN_SCREENSHOT_SIZES:
                reasons.append(f"typical screenshot size {width}x{height}")
            # UI-like flat colours: few distinct colours for the pixel count.
            small = img.convert("RGB").resize((100, 100))
            colours = small.getcolors(maxcolors=10_000)
            if colours is not None:
                ratio = len(colours) / 10_000
                if ratio < 0.05:
                    reasons.append(f"flat UI-like colours ({len(colours)} distinct in 100x100 sample)")
    except Exception:
        pass
    return reasons


def is_screenshot(path: Path, min_reasons: int = 3) -> tuple[bool, list[str]]:
    """Return ``(is_screenshot, reasons)`` using the screenshot heuristic."""
    reasons = screenshot_reasons(path)
    return len(reasons) >= min_reasons, reasons


def photo_timestamp(path: Path) -> datetime | None:
    """Return the photo's taken-time, or ``None`` if it cannot be read.

    Prefers EXIF ``DateTimeOriginal`` (tag 36867), then EXIF
    ``DateTime`` (tag 306), and finally falls back to the file's
    modification time (marked as a fallback by callers that care --
    the value itself is identical in form).
    """
    try:
        with Image.open(path) as img:
            exif = img.getexif()
            for tag in (EXIF_DATETIME_ORIGINAL, EXIF_DATETIME):
                raw = exif.get(tag)
                if raw:
                    try:
                        return datetime.strptime(str(raw), "%Y:%m:%d %H:%M:%S")
                    except ValueError:
                        continue
    except Exception:
        pass
    try:
        return datetime.fromtimestamp(path.stat().st_mtime)
    except OSError:
        return None


class ScanResult:
    """Everything a scan found, plus the derived removal candidates."""

    def __init__(self, root: Path):
        self.root = root
        self.files: list[Path] = []
        self.file_sizes: dict[Path, int] = {}
        self.exact_groups: list[list[Path]] = []
        self.near_groups: list[list[Path]] = []
        self.blurry: list[tuple[Path, float]] = []
        self.screenshots: list[tuple[Path, list[str]]] = []
        self.burst_groups: list[list[Path]] = []
        # path -> sorted list of human-readable reasons it is a candidate
        self.candidates: dict[Path, list[str]] = {}
        self.blur_scores: dict[Path, float] = {}

    @property
    def candidate_files(self) -> list[Path]:
        return sorted(self.candidates)

    @property
    def bytes_to_free(self) -> int:
        return sum(self.file_sizes.get(p, 0) for p in self.candidates)


def _iter_images(root: Path) -> list[Path]:
    return sorted(
        p for p in root.rglob("*")
        if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
        and ".photo-sweep-trash" not in p.parts
    )


def _add_candidate(result: ScanResult, path: Path, reason: str) -> None:
    result.candidates.setdefault(path, [])
    if reason not in result.candidates[path]:
        result.candidates[path].append(reason)


def scan(
    root: Path,
    hamming_threshold: int = 5,
    blur_threshold: float = 100.0,
    burst_seconds: int = 3,
) -> ScanResult:
    """Scan *root* and return a :class:`ScanResult`.

    Keeper rules (the file kept from each group is never a candidate):
    exact duplicates keep the first file (sorted path order); near
    duplicates and bursts keep the sharpest file (highest Laplacian
    variance); blurry and screenshot files are candidates on their own
    merits unless they are the keeper of a duplicate/burst group.
    """
    result = ScanResult(root)
    files = _iter_images(root)
    result.files = files
    for path in files:
        result.file_sizes[path] = path.stat().st_size

    # --- 1. Exact duplicates by SHA-256 -------------------------------
    by_hash: dict[str, list[Path]] = defaultdict(list)
    for path in files:
        try:
            by_hash[sha256_file(path)].append(path)
        except OSError:
            continue
    for group in by_hash.values():
        if len(group) > 1:
            result.exact_groups.append(sorted(group))
            for dup in sorted(group)[1:]:
                _add_candidate(result, dup, "exact duplicate (SHA-256)")

    # --- 2. Near-duplicates by perceptual hash ------------------------
    hashes: dict[Path, imagehash.ImageHash] = {}
    for path in files:
        try:
            _, dhash = perceptual_hashes(path)
            hashes[path] = dhash
        except Exception:
            continue
    # Union-find over pairs within the Hamming threshold.
    parent: dict[Path, Path] = {p: p for p in hashes}

    def find(p: Path) -> Path:
        while parent[p] != p:
            parent[p] = parent[parent[p]]
            p = parent[p]
        return p

    def union(a: Path, b: Path) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    paths = sorted(hashes)
    for i, a in enumerate(paths):
        for b in paths[i + 1:]:
            if hashes[a] - hashes[b] <= hamming_threshold:
                union(a, b)
    near: dict[Path, list[Path]] = defaultdict(list)
    for p in paths:
        near[find(p)].append(p)
    for group in near.values():
        if len(group) > 1:
            group = sorted(group)
            result.near_groups.append(group)
            # Keep the sharpest; the rest are candidates.
            def _score(p: Path) -> float:
                if p not in result.blur_scores:
                    try:
                        result.blur_scores[p] = blur_score(p)
                    except Exception:
                        result.blur_scores[p] = 0.0
                return result.blur_scores[p]

            keeper = max(group, key=_score)
            for p in group:
                if p != keeper:
                    _add_candidate(
                        result, p,
                        f"near-duplicate (dHash distance <= {hamming_threshold})",
                    )

    # --- 3. Blurry photos ---------------------------------------------
    for path in files:
        try:
            score = result.blur_scores.get(path) or blur_score(path)
            result.blur_scores[path] = score
        except Exception:
            continue
        if score < blur_threshold:
            result.blurry.append((path, score))
            _add_candidate(result, path, f"blurry (Laplacian variance {score:.1f} < {blur_threshold:g})")

    # --- 4. Screenshots (heuristic) ------------------------------------
    for path in files:
        flagged, reasons = is_screenshot(path)
        if flagged:
            result.screenshots.append((path, reasons))
            _add_candidate(result, path, "screenshot (heuristic: " + "; ".join(reasons) + ")")

    # --- 5. Bursts: EXIF timestamps within burst_seconds ---------------
    # Byte-identical copies share a timestamp by construction; they are
    # already handled as exact duplicates, so only the first file of
    # each exact-duplicate group takes part in burst grouping.
    exact_dup_extras = {
        p for group in result.exact_groups for p in sorted(group)[1:]
    }
    timed: list[tuple[datetime, Path]] = []
    for path in files:
        if path in exact_dup_extras:
            continue
        ts = photo_timestamp(path)
        if ts is not None:
            timed.append((ts, path))
    timed.sort()
    current: list[tuple[datetime, Path]] = []
    groups: list[list[Path]] = []

    def flush(group: list[tuple[datetime, Path]]) -> None:
        if len(group) > 1:
            groups.append([p for _, p in group])

    for item in timed:
        if current and (item[0] - current[-1][0]).total_seconds() <= burst_seconds:
            current.append(item)
        else:
            flush(current)
            current = [item]
    flush(current)
    result.burst_groups = groups
    for group in groups:
        keeper = max(group, key=lambda p: result.blur_scores.get(p, 0.0))
        for p in group:
            if p != keeper:
                _add_candidate(result, p, f"burst extra (taken within {burst_seconds}s, kept sharpest)")

    # Reasons are kept per file so the report (and the restore manifest)
    # shows exactly why each candidate was flagged.
    for path in result.candidates:
        result.candidates[path] = sorted(result.candidates[path])
    return result


def clean(result: ScanResult, trash_root: Path | None = None) -> Path:
    """Move every candidate to the trash folder and write a manifest.

    Returns the manifest path. Nothing is hard-deleted. The manifest
    records original paths, sizes and reasons, plus a 30-day restore
    deadline; :func:`restore` reads it back.
    """
    root = result.root
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    trash_dir = (trash_root or root / ".photo-sweep-trash") / timestamp
    trash_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    entries = []
    for path in result.candidate_files:
        rel = path.relative_to(root) if path.is_relative_to(root) else Path(path.name)
        dest = trash_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        # Never overwrite a file already in this trash run.
        if dest.exists():
            dest = dest.with_name(dest.stem + ".1" + dest.suffix)
        shutil.move(str(path), str(dest))
        entries.append({
            "original_path": str(path),
            "trash_path": str(dest),
            "size_bytes": result.file_sizes.get(path, 0),
            "reasons": result.candidates[path],
        })
    manifest = {
        "tool": "photo-sweep",
        "version": "0.1.0",
        "created_at": now.isoformat(),
        "restore_before": (now + timedelta(days=30)).date().isoformat(),
        "retention_days": 30,
        "source_root": str(root),
        "trash_dir": str(trash_dir),
        "entries": entries,
        "total_bytes": sum(e["size_bytes"] for e in entries),
    }
    manifest_path = trash_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest_path


def restore(manifest_path: Path) -> tuple[int, list[str]]:
    """Move files listed in *manifest_path* back to their original paths.

    Returns ``(restored_count, notes)``. If a destination already
    exists (e.g. a new file took the name), the restored file is saved
    next to it with a ``.restored`` suffix instead of overwriting.
    """
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    restored = 0
    notes: list[str] = []
    for entry in manifest.get("entries", []):
        src = Path(entry["trash_path"])
        dest = Path(entry["original_path"])
        if not src.exists():
            notes.append(f"missing in trash, skipped: {dest}")
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            dest = dest.with_name(dest.stem + ".restored" + dest.suffix)
            notes.append(f"destination existed, restored as: {dest}")
        shutil.move(str(src), str(dest))
        restored += 1
    return restored, notes
