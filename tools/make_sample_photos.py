#!/usr/bin/env python3
"""Generate the bundled sample photo set for photo-sweep demos.

Creates small, fully synthetic images with Pillow -- no downloads, no
real photos, no people. Run from the repo root:

    python tools/make_sample_photos.py

The set is designed so every detector fires at least once:

* ``photo_sharp.jpg``         -- a crisp, detailed "photo" (the keeper)
* ``photo_sharp_copy.jpg``    -- byte-identical copy -> exact duplicate
* ``photo_near.jpg``          -- same scene, slightly brighter + a small
                                 added shape -> near-duplicate
* ``photo_blurry.jpg``        -- the same scene, heavily blurred
* ``Screenshot_2026-12-05-100500.png`` -- tall flat-colour PNG that
                                 looks like a phone screenshot
* ``burst_001/002/003.jpg``   -- three frames taken 1 second apart
                                 (EXIF), sharpest is burst_002

EXIF DateTimeOriginal is set on the dated files so burst grouping and
timestamps work without any real camera files.
"""

from __future__ import annotations

import random
import shutil
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT = REPO_ROOT / "sample-data"

EXIF_DATETIME_ORIGINAL = 36867
EXIF_DATETIME = 306


def _exif(dt: str) -> Image.Exif:
    exif = Image.Exif()
    exif[EXIF_DATETIME_ORIGINAL] = dt
    exif[EXIF_DATETIME] = dt
    return exif


def base_scene(seed: int = 7, size: tuple[int, int] = (800, 600), style: int = 0) -> Image.Image:
    """A deterministic, detail-rich synthetic 'photo'.

    ``style`` changes the low-frequency content (gradient direction and
    one large solid shape) so that different scenes get clearly
    different perceptual hashes, while frames of the same scene stay
    close. Without this, every synthetic scene would share one
    gradient and dHash would lump unrelated photos together.
    """
    rng = random.Random(seed)
    img = Image.new("RGB", size)
    px = img.load()
    for y in range(size[1]):
        for x in range(size[0]):
            if style == 0:
                px[x, y] = (
                    (x * 255 // size[0] + y // 4) % 256,
                    (y * 255 // size[1] + x // 6) % 256,
                    128 + ((x + y) % 64),
                )
            else:
                px[x, y] = (
                    40 + ((y * 200 // size[1]) % 180),
                    (x * 255 // size[0] + y // 3) % 256,
                    (x * 180 // size[0] + 60) % 256,
                )
    draw = ImageDraw.Draw(img)
    if style == 0:
        draw.rectangle([40, 40, 320, 220], fill=(255, 220, 0))
        draw.ellipse([80, 70, 280, 190], fill=(30, 30, 160))
    else:
        draw.ellipse([480, 330, 760, 560], fill=(0, 200, 220))
        draw.rectangle([520, 380, 720, 510], fill=(240, 240, 240))
    for _ in range(60):
        x, y = rng.randint(0, size[0] - 40), rng.randint(0, size[1] - 40)
        draw.ellipse([x, y, x + rng.randint(10, 60), y + rng.randint(10, 60)],
                     outline=(255, 255, 255), width=3)
        draw.line([x, y, x + 80, y + 40], fill=(0, 0, 0), width=2)
    # Deterministic speckle noise: this is what makes the image "sharp"
    # (high Laplacian variance) and what blur removes.
    for _ in range(4000):
        x, y = rng.randint(0, size[0] - 1), rng.randint(0, size[1] - 1)
        v = rng.randint(0, 255)
        px[x, y] = (v, v, v)
    return img


def main() -> int:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)

    sharp = base_scene()
    sharp.save(OUT / "photo_sharp.jpg", exif=_exif("2026:12:05 10:00:00"), quality=92)

    # Exact duplicate: byte-identical copy.
    shutil.copyfile(OUT / "photo_sharp.jpg", OUT / "photo_sharp_copy.jpg")

    # Near-duplicate: same scene, a little brighter, one extra shape,
    # and a touch softer than the original so the original stays keeper.
    near = base_scene()
    draw = ImageDraw.Draw(near)
    draw.rectangle([550, 40, 760, 120], fill=(255, 220, 0))
    draw.ellipse([600, 60, 710, 100], fill=(30, 30, 30))
    near = near.point(lambda v: min(255, int(v * 1.08)))
    near = near.filter(ImageFilter.GaussianBlur(radius=0.7))
    near.save(OUT / "photo_near.jpg", exif=_exif("2026:12:05 10:00:30"), quality=92)

    # Blurry version of the same scene.
    blurry = base_scene().filter(ImageFilter.GaussianBlur(radius=8))
    blurry.save(OUT / "photo_blurry.jpg", exif=_exif("2026:12:05 10:01:00"), quality=92)

    # Fake screenshot: tall, flat colours, PNG, screenshot filename.
    shot = Image.new("RGB", (1080, 2400), (245, 245, 245))
    draw = ImageDraw.Draw(shot)
    draw.rectangle([0, 0, 1080, 140], fill=(255, 255, 255))
    draw.rectangle([60, 200, 1020, 700], fill=(220, 235, 255))
    draw.rectangle([60, 760, 1020, 1260], fill=(255, 255, 255))
    draw.rectangle([60, 1320, 1020, 1820], fill=(230, 255, 230))
    for y in range(300, 650, 60):
        draw.rectangle([100, y, 900, y + 24], fill=(120, 140, 180))
    shot.save(OUT / "Screenshot_2026-12-05-100500.png")

    # Burst: three frames 1 s apart, a different scene (style 1) from
    # the photo_* set; the middle one is the sharpest.
    for i, (name, dt, blur) in enumerate([
        ("burst_001.jpg", "2026:12:05 10:10:00", 2),
        ("burst_002.jpg", "2026:12:05 10:10:01", 0),
        ("burst_003.jpg", "2026:12:05 10:10:02", 2),
    ]):
        frame = base_scene(seed=20 + i, style=1)
        if blur:
            frame = frame.filter(ImageFilter.GaussianBlur(radius=blur))
        frame.save(OUT / name, exif=_exif(dt), quality=92)

    files = sorted(p.name for p in OUT.iterdir())
    print(f"Wrote {len(files)} sample files to {OUT}:")
    for name in files:
        print(f"  {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
