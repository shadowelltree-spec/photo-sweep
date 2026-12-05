"""Small tests for photo-sweep. Run: python -m pytest tests/  (or unittest)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from photo_sweep.core import blur_score, is_screenshot, photo_timestamp, restore, scan, clean  # noqa: E402
from tools.make_sample_photos import main as make_samples  # noqa: E402

SAMPLE = Path(__file__).resolve().parent.parent / "sample-data"


class TestPhotoSweep(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        make_samples()

    def test_scan_finds_all_categories(self):
        result = scan(SAMPLE)
        self.assertEqual(len(result.files), 8)
        self.assertEqual(len(result.exact_groups), 1)   # sharp + copy
        self.assertTrue(any(len(g) >= 2 for g in result.near_groups))
        self.assertTrue(any(p.name == "photo_blurry.jpg" for p, _ in result.blurry))
        self.assertTrue(any(p.name.startswith("Screenshot_") for p, _ in result.screenshots))
        self.assertEqual(len(result.burst_groups), 1)
        self.assertTrue(result.candidates)
        # The keeper must never be a candidate for its own exact-duplicate group.
        self.assertNotIn(SAMPLE / "photo_sharp.jpg", result.candidates)

    def test_blur_scores_separate_sharp_from_blurry(self):
        sharp = blur_score(SAMPLE / "photo_sharp.jpg")
        blurry = blur_score(SAMPLE / "photo_blurry.jpg")
        self.assertGreater(sharp, blurry)
        self.assertGreater(sharp, 100.0)
        self.assertLess(blurry, 100.0)

    def test_screenshot_heuristic(self):
        flagged, reasons = is_screenshot(SAMPLE / "Screenshot_2026-12-05-100500.png")
        self.assertTrue(flagged)
        self.assertGreaterEqual(len(reasons), 3)
        flagged, _ = is_screenshot(SAMPLE / "photo_sharp.jpg")
        self.assertFalse(flagged)

    def test_burst_timestamps(self):
        ts = photo_timestamp(SAMPLE / "burst_001.jpg")
        self.assertIsNotNone(ts)
        self.assertEqual((ts.hour, ts.minute, ts.second), (10, 10, 0))

    def test_clean_and_restore_round_trip(self):
        import shutil
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "photos"
            shutil.copytree(SAMPLE, copy)
            result = scan(copy)
            self.assertTrue(result.candidates)
            manifest = clean(result)
            self.assertTrue(manifest.is_file())
            self.assertTrue(all(not (copy / p.name).exists() or p.name == "photo_sharp.jpg"
                                for p in result.candidate_files))
            restored, _notes = restore(manifest)
            self.assertEqual(restored, len(result.candidates))
            for p in result.candidate_files:
                self.assertTrue((copy / p.name).exists(), p)


if __name__ == "__main__":
    unittest.main()
