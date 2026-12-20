import csv
import hashlib
import tempfile
import unittest
from pathlib import Path

from PIL import Image
from migrate_capture import migrate, records
from wastelens_test import WASTE_FIELDS


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.source = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.dest = self.source / "live"
        self.log = self.source / "waste_log.csv"
        self.photos = self.source / "photos"
        self.photos.mkdir()
        self.add("synthetic")
        (self.source / ".sample-log.sha256").write_text(hashlib.sha256(self.log.read_bytes()).hexdigest())
        self.add("verified")

    def add(self, key, name=None):
        photo = name or key + ".jpg"
        row = dict.fromkeys(WASTE_FIELDS, "")
        row.update(id=key, photo=photo, grams="115", reading_g="115", prev_reading_g="0",
                   time="2026-12-20T12:00:00", dish="prep scraps", source="staff")
        header = not self.log.exists()
        with self.log.open("a", newline="") as out:
            writer = csv.DictWriter(out, WASTE_FIELDS)
            if header:
                writer.writeheader()
            writer.writerow(row)
        if not name:
            Image.new("RGB", (10, 10)).save(self.photos / photo)

    def test_dry_run_and_sample_prefix_exclusion(self):
        original = self.log.read_bytes()
        migrate(self.source, self.dest, ["verified"])
        self.assertFalse(self.dest.exists())
        with self.assertRaisesRegex(ValueError, "generated"):
            migrate(self.source, self.dest, ["synthetic"], True)
        migrate(self.source, self.dest, ["verified"], True)
        self.assertEqual(list(records((self.dest / "waste_log.csv").read_bytes())), ["verified"])
        self.assertEqual(original, self.log.read_bytes())
        self.assertEqual((self.photos / "verified.jpg").read_bytes(), (self.dest / "photos/verified.jpg").read_bytes())

    def test_duplicate_and_unrelated_destination(self):
        migrate(self.source, self.dest, ["verified"], True)
        target = self.dest / "waste_log.csv"
        original = target.read_bytes()
        with self.assertRaisesRegex(ValueError, "collision"):
            migrate(self.source, self.dest, ["verified"], True)
        self.add("second")
        (self.dest / "photos/second.jpg").write_bytes(b"unrelated")
        with self.assertRaisesRegex(ValueError, "collision"):
            migrate(self.source, self.dest, ["second"], True)
        self.assertEqual(original, target.read_bytes())
        self.assertEqual((self.dest / "photos/second.jpg").read_bytes(), b"unrelated")

    def test_unsafe_and_missing_photos(self):
        for i, name in enumerate(("../outside.jpg", r"C:\\private.jpg", "CON.jpg", "/root.jpg")):
            self.add(str(i), name)
            with self.assertRaisesRegex(ValueError, "Unsafe"):
                migrate(self.source, self.dest, [str(i)], True)
        self.add("missing", "missing.jpg")
        with self.assertRaisesRegex(ValueError, "Missing photo"):
            migrate(self.source, self.dest, ["missing"], True)
        self.assertFalse(self.dest.exists())
