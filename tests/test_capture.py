import csv
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path
from threading import Event
from unittest.mock import patch

import cv2
import numpy as np

import wastelens_test as capture


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.env = self.enterContext(patch.dict(os.environ))
        os.environ.pop("WASTELENS_DATASET", None)
        self.worker = self.enterContext(ThreadPoolExecutor(max_workers=1))
        self.ai = self.enterContext(patch.object(capture, "ask_gemini"))
        self.session = self.new_session()
        self.frame = np.zeros((16, 20, 3), dtype=np.uint8)
        self.boxes = {"food": [0, 0, 10, 10], "display": [10, 0, 10, 10]}

    def new_session(self):
        return capture.CaptureSession(self.worker, capture.dataset_dir(self.root),
                                      None, "mock", ["prep scraps"])

    def finish(self):
        done, _ = wait([self.session.pending[0]], timeout=2)
        self.assertTrue(done)
        self.session.poll()

    def measure(self, grams):
        self.ai.return_value = {"dish": "prep scraps", "display_text": str(grams), "confidence": .95}
        self.session.trigger(self.frame, self.boxes)
        self.finish()

    def rows(self):
        with (self.session.data / "waste_log.csv").open(encoding="utf-8", newline="") as stream:
            return list(csv.DictReader(stream))

    def test_dataset_isolation(self):
        legacy = self.root / "data/waste_log.csv"
        legacy.write_bytes(b"legacy")
        self.assertEqual(self.session.data, self.root / "data/live")
        self.measure(0)
        self.measure(115)
        os.environ["WASTELENS_DATASET"] = "demo"
        self.session = self.new_session()
        self.assertEqual(self.session.data, self.root / "data/demo")
        self.measure(0)
        self.measure(20)
        self.assertEqual([r["grams"] for r in self.rows()], ["20"])
        self.assertEqual(legacy.read_bytes(), b"legacy")
        os.environ["WASTELENS_DATASET"] = "live"
        self.session = self.new_session()
        self.assertEqual([r["grams"] for r in self.rows()], ["115"])
        os.environ["WASTELENS_DATASET"] = "../"
        with self.assertRaises(ValueError):
            self.new_session()

    def test_positive_deltas_and_dashboard_contract(self):
        for reading in (0, 115, 200, 200):
            self.measure(reading)
        rows = self.rows()
        self.assertEqual([r["grams"] for r in rows], ["115", "85"])
        self.assertEqual([r["prev_reading_g"] for r in rows], ["0", "115"])
        self.assertEqual([r["reading_g"] for r in rows], ["115", "200"])
        self.assertEqual(list(rows[0]), "id time dish grams reading_g prev_reading_g ai_dish ai_reading_g confidence source display_text photo".split())
        self.assertEqual(len({r["id"] for r in rows}), 2)
        for row in rows:
            self.assertEqual(row["photo"], row["id"] + ".jpg")
            self.assertEqual(Path(row["photo"]).name, row["photo"])
            self.assertIsNotNone(cv2.imread(str(self.session.data / "photos" / row["photo"])))
            self.assertEqual(row["ai_reading_g"], row["reading_g"])
            self.assertEqual(row["source"], "ai")
        self.assertTrue((self.session.data / "waste_log.csv.lock").exists())

    def test_failures_preserve_confirmed_baseline(self):
        self.measure(0)
        self.ai.side_effect = RuntimeError("mock API failure")
        self.measure(115)
        self.assertTrue(self.session.status.startswith("Error"))
        self.assertEqual(self.session.previous, 0)
        self.ai.side_effect = None
        self.measure(115)
        with patch.object(capture.os, "replace", side_effect=PermissionError("mock write failure")):
            self.measure(200)
        self.assertEqual(self.session.previous, 115)
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual(len(list((self.session.data / "photos").glob("*.jpg"))), 1)
        self.measure(200)
        self.assertEqual(self.rows()[-1]["grams"], "85")

    def test_duplicate_trigger_during_request(self):
        self.measure(0)
        release = Event()
        def delayed(client, model, before, after, display, categories):
            self.assertTrue(release.wait(2))
            for image in (before, after, display):
                self.assertFalse(image.flags.writeable)
                self.assertFalse(image.any())
            return {"dish": "prep scraps", "reading_g": 115, "confidence": .95}
        self.ai.side_effect = delayed
        self.session.trigger(self.frame, self.boxes)
        self.frame.fill(255)
        self.session.trigger(self.frame, self.boxes)
        self.session.poll()
        self.assertEqual(self.session.status, "Analyzing")
        release.set()
        self.finish()
        self.assertEqual(self.ai.call_count, 2)  # baseline plus one deposit
        self.assertEqual([r["grams"] for r in self.rows()], ["115"])
