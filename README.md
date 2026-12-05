# photo-sweep （相册大扫除）

A Python CLI that cleans up a local photo folder: exact duplicates,
near-duplicates, blurry photos, screenshots and bursts — **safely**.

> **Safety first.** `photo-sweep` never hard-deletes anything. It runs in
> dry-run mode by default, only moves files after an explicit `--clean --yes`
> confirmation, moves them to a trash folder (never deletes), and writes a
> restore manifest JSON that can put everything back for 30 days. All
> processing is **local** — no photo is ever uploaded anywhere.

[中文文档](README.zh-CN.md)

## What it finds

| Check | How it works |
|---|---|
| Exact duplicates | SHA-256 file hash |
| Near-duplicates | Perceptual hash (dHash via `imagehash`), configurable Hamming-distance threshold (`--threshold`, default 5); the sharpest photo in each group is kept |
| Blurry photos | Laplacian variance below a threshold (`--blur-threshold`, default 100). Uses OpenCV when installed, otherwise a pure NumPy implementation of the same 3×3 Laplacian kernel — same quantity, same results |
| Screenshots | Heuristic only: filename patterns (`Screenshot`, `Screen Shot`, …), PNG format, extreme aspect ratio, typical screenshot resolutions, flat UI-like colours. Documented as a heuristic — it can be wrong, which is why dry-run review comes first |
| Bursts | Photos whose EXIF taken-time is within N seconds of each other (`--burst-seconds`, default 3); the sharpest one is kept |

## Install

```bash
git clone https://github.com/<you>/photo-sweep.git
cd photo-sweep
pip install -r requirements.txt
# Optional, for OpenCV-based blur detection:
# pip install opencv-python-headless
```

Requires Python 3.9+ and `Pillow`, `imagehash`, `numpy`. OpenCV is
optional: if it is missing, blur detection falls back to NumPy and the
program prints `Blur detection: NumPy fallback (opencv not installed)`.

## Usage

```bash
# See all options
python -m photo_sweep --help

# Demo on the bundled, synthetically generated sample photos (dry run)
python -m photo_sweep --demo

# Preview what would be cleaned in your own folder (default: dry run)
python -m photo_sweep --path ~/Pictures --dry-run

# Actually move candidates to trash — requires explicit confirmation
python -m photo_sweep --path ~/Pictures --clean --yes

# Restore everything from a clean run, using its manifest
python -m photo_sweep --restore ~/Pictures/.photo-sweep-trash/20261205T100007Z/manifest.json

# Tune the detectors
python -m photo_sweep --path ~/Pictures --threshold 8 --blur-threshold 80 --burst-seconds 5
```

`--clean` without `--yes` is refused with an error — there is no way to
clean by accident.

## How safe cleaning works

1. **Dry-run preview (default).** Nothing is moved; the report lists every
   candidate, why it was flagged, and how many bytes would be freed.
2. **Explicit confirmation.** `--clean` requires `--yes`.
3. **Move to trash, never delete.** Candidates go to
   `<photos>/.photo-sweep-trash/<UTC timestamp>/`, keeping their relative
   paths.
4. **Restore manifest.** A `manifest.json` is written next to the trashed
   files, recording every original path, size and reason, plus
   `restore_before` — 30 days after the clean. Restore with
   `--restore <manifest>`; if a file with the same name has since appeared
   at the original location, the restored file is saved with a `.restored`
   suffix instead of overwriting it.

## Example run

Real output of `python -m photo_sweep --demo` (bundled sample data,
NumPy fallback — OpenCV was not installed in that environment):

```
Demo: scanning bundled sample data (dry run)
Scanned: /home/hatch/workspace/github-projects/photo-sweep/sample-data  (8 image files)
Blur detection: NumPy fallback (opencv not installed)

Exact duplicate groups: 1
  exact duplicates:
    photo_sharp.jpg
    photo_sharp_copy.jpg
Near-duplicate groups: 2
  near-duplicates:
    burst_001.jpg
    burst_002.jpg
    burst_003.jpg
  near-duplicates:
    photo_blurry.jpg
    photo_near.jpg
    photo_sharp.jpg
    photo_sharp_copy.jpg
Blurry photos: 4
  Screenshot_2026-12-05-100500.png  (Laplacian variance 68.4)
  burst_001.jpg  (Laplacian variance 12.4)
  burst_003.jpg  (Laplacian variance 12.5)
  photo_blurry.jpg  (Laplacian variance 2.0)
Screenshots (heuristic): 1
  Screenshot_2026-12-05-100500.png  (filename matches Screenshot/Screen Shot pattern; PNG format (screenshots are usually PNG); extreme aspect ratio 0.45; typical screenshot size 1080x2400; flat UI-like colours (67 distinct in 100x100 sample))
Burst groups: 1
  burst:
    burst_001.jpg
    burst_002.jpg
    burst_003.jpg

Candidates to move to trash: 6 file(s), 495.1 KB would be freed
  - .../sample-data/Screenshot_2026-12-05-100500.png  [blurry (Laplacian variance 68.4 < 100); screenshot (heuristic: ...)]
  - .../sample-data/burst_001.jpg  [blurry (Laplacian variance 12.4 < 100); burst extra (taken within 3s, kept sharpest); near-duplicate (dHash distance <= 5)]
  - .../sample-data/burst_003.jpg  [blurry (Laplacian variance 12.5 < 100); burst extra (taken within 3s, kept sharpest); near-duplicate (dHash distance <= 5)]
  - .../sample-data/photo_blurry.jpg  [blurry (Laplacian variance 2.0 < 100); near-duplicate (dHash distance <= 5)]
  - .../sample-data/photo_near.jpg  [near-duplicate (dHash distance <= 5)]
  - .../sample-data/photo_sharp_copy.jpg  [exact duplicate (SHA-256); near-duplicate (dHash distance <= 5)]

DRY RUN: nothing was moved or deleted. Run with --clean --yes to move candidates to trash.
```

The two keepers — `photo_sharp.jpg` and `burst_002.jpg` (the sharpest
burst frame) — are never candidates. The same demo run with OpenCV
installed produces identical results (same blur scores, same 6
candidates); only the `Blur detection:` line changes to `OpenCV`.

A clean + restore cycle on a copy of the sample set was verified:
`--clean` without `--yes` exits with an error and moves nothing;
`--clean --yes` moves 6 files and leaves the 2 keepers; `--restore`
with the manifest brings all 6 back. See `demo-output.txt` for the
full dry-run output.

## Sample data

`sample-data/` contains 8 small images generated programmatically by
`tools/make_sample_photos.py` (Pillow only — no downloads, no real
photos):

- `photo_sharp.jpg` — crisp keeper; `photo_sharp_copy.jpg` — byte-identical copy
- `photo_near.jpg` — same scene, slightly brighter/softer (near-duplicate)
- `photo_blurry.jpg` — heavily blurred version of the same scene
- `Screenshot_2026-12-05-100500.png` — tall, flat-colour fake screenshot
- `burst_001/002/003.jpg` — three frames 1 s apart (EXIF), middle one sharpest

Regenerate them any time with `python tools/make_sample_photos.py`.

## Tests

```bash
python -m unittest discover -s tests -v   # 5 tests, includes a clean+restore round trip
```

## Project layout

```
photo-sweep/
├── photo_sweep/
│   ├── __init__.py      # version
│   ├── __main__.py      # python -m photo_sweep
│   ├── cli.py           # argument parsing, reporting, safety gates
│   └── core.py          # hashing, blur, screenshot heuristic, bursts, trash/restore
├── tools/
│   └── make_sample_photos.py
├── tests/
│   └── test_photo_sweep.py
├── sample-data/         # generated demo photos
├── demo-output.txt      # real --demo output
├── requirements.txt
├── pyproject.toml
├── README.md
├── README.zh-CN.md
└── LICENSE
```

## Acknowledgements / inspiration

This project was written from scratch for this repository; no code was
copied from any existing project. The *idea* is inspired by well-known
tools in this space, which are worth a look if you need a GUI or a
different feature set:

- [dupeGuru](https://dupe-guru.github.io/) — cross-platform duplicate finder
- [czkawka](https://github.com/qarmin/czkawka) — fast duplicate / similar-image finder (Rust)
- [VisiPics](http://www.visipics.info/) — classic similar-image finder
- [fdupes](https://github.com/adrianlopezroche/fdupes) / [jdupes](https://github.com/jbruchon/jdupes) — exact-duplicate finders

What `photo-sweep` adds over those is the combination of all five checks
in one small CLI with a safety-first workflow (dry-run by default,
trash + 30-day restore manifest, no hard delete).

## License

MIT — see [LICENSE](LICENSE).
