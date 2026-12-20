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
from filelock import FileLock

import wastelens_test as capture


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.env = self.enterContext(patch.dict(os.environ))
        os.environ.pop("WASTELENS_DATASET", None)
        self.worker = self.enterContext(ThreadPoolExecutor(max_workers=1))
        self.ai = self.enterContext(patch.object(capture, "ask_gemini"))
        self.real_read_display = capture.read_display
        self.display = self.enterContext(patch.object(capture, "read_display", return_value={"reading_g": 0}))
        self.session = self.new_session()
        self.frame = np.zeros((16, 20, 3), dtype=np.uint8)
        self.boxes = {"food": [0, 0, 10, 10], "display": [10, 0, 10, 10]}

    def new_session(self):
        return capture.CaptureSession(self.worker, capture.dataset_dir(self.root),
                                      None, "mock", ["prep scraps"])

    def finish(self):
        done, _ = wait([self.session.pending], timeout=2)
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
        # The log is written under waste_log.csv.lock and the lock is released afterwards. The lock file
        # itself is removed on release on Windows, so check that the lock is free, not that the file exists.
        with FileLock(str(self.session.data / "waste_log.csv.lock"), timeout=0):
            pass

    def test_failures_preserve_confirmed_baseline(self):
        self.measure(0)
        self.ai.side_effect = RuntimeError("mock API failure")
        self.measure(115)
        self.assertTrue(self.session.state == "error")
        self.assertEqual(self.session.previous, 0)
        self.ai.side_effect = None
        self.session.control(ord("t"))
        self.finish()
        with patch.object(capture.os, "replace", side_effect=PermissionError("mock write failure")):
            self.measure(200)
        self.assertEqual(self.session.previous, 115)
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual(len(list((self.session.data / "photos").glob("*.jpg"))), 1)
        self.session.control(ord("t"))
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
        self.assertEqual(self.session.state, "analyzing")
        release.set()
        self.finish()
        self.assertEqual(self.ai.call_count, 1)  # baseline used the scale-only request
        self.assertEqual([r["grams"] for r in self.rows()], ["115"])

    def test_decrease_requires_explicit_reset(self):
        self.measure(0)
        self.measure(115)
        self.measure(0)
        self.assertEqual(self.session.state, "review")
        self.session.control(13)
        self.assertEqual(self.session.previous, 115)
        self.session.control(ord("b"))
        self.session.control(ord("y"))
        self.assertIsNone(self.session.previous)
        self.assertEqual(len(self.rows()), 1)

    def test_original_snapshot_and_reconciliation(self):
        self.measure(0)
        self.frame.fill(77)
        self.ai.return_value = {"dish": "prep scraps", "reading_g": 115, "confidence": .95}
        self.session.trigger(self.frame, self.boxes)
        self.frame.fill(188)
        self.session.observe(self.frame, self.boxes, 6)
        self.finish()
        self.assertEqual(self.session.state, "reconcile")
        first = self.rows()[0]
        image = cv2.imread(str(self.session.data / "photos" / first["photo"]))
        self.assertEqual(int(image.mean()), 77)
        self.measure(200)
        self.assertEqual(self.session.state, "review")
        self.session.control(13)
        self.assertEqual(self.rows()[1]["source"], "staff")
        self.assertEqual(self.rows()[1]["grams"], "85")
        self.assertEqual(self.session.state, "ready")

    def test_correction_preserves_ai_evidence(self):
        self.measure(0)
        self.ai.return_value = {"dish": "unknown food", "reading_g": 119, "confidence": .99}
        self.session.trigger(self.frame, self.boxes)
        self.finish()
        self.assertEqual(self.session.state, "review")
        for key in "cw115":
            self.session.control(ord(key))
        self.session.control(13)
        row, = self.rows()
        self.assertEqual((row["dish"], row["ai_dish"]), ("prep scraps", "unknown food"))
        self.assertEqual((row["reading_g"], row["ai_reading_g"]), ("115", "119"))

    def test_unreadable_and_invalid_numeric_values(self):
        self.measure(0)
        self.ai.return_value = {"dish": "prep scraps", "display_text": "?", "reading_g": None}
        self.session.trigger(self.frame, self.boxes)
        self.finish()
        self.assertEqual(self.session.state, "review")
        for key in "w115":
            self.session.control(ord(key))
        self.session.control(13)
        self.assertEqual(self.rows()[0]["ai_reading_g"], "")
        for bad in (float("inf"), float("nan"), True, "x"):
            self.assertIsNone(capture.reading_of({"reading_g": bad}))

    def test_timeout_authentication_and_rate_limit(self):
        class Denied(Exception):
            code = 403
        class Limited(Exception):
            code = 429
        self.measure(0)
        with patch.object(capture.time, "sleep"):
            self.ai.side_effect = TimeoutError()
            self.measure(115)
            self.assertEqual(self.ai.call_count, 2)
            self.assertEqual(self.session.previous, 0)
            self.ai.side_effect = Denied("secret-marker")
            self.session.control(ord("t"))
            self.finish()
            self.assertEqual(self.ai.call_count, 3)
            self.assertNotIn("secret-marker", self.session.status)
            self.ai.side_effect = [Limited(), {"dish": "prep scraps", "reading_g": 115, "confidence": .95}]
            self.session.control(ord("t"))
            self.finish()
        self.assertEqual(self.ai.call_count, 5)
        self.assertEqual(self.rows()[0]["grams"], "115")

    def test_invalid_response_and_skip(self):
        self.measure(0)
        self.ai.return_value = []
        self.session.trigger(self.frame, self.boxes)
        self.finish()
        self.assertEqual(self.session.state, "error")
        self.session.control(ord("s"))
        self.assertEqual(self.session.state, "reconcile")
        self.assertEqual(self.session.previous, 0)

    def test_motion_burst_yields_one_settled_trigger(self):
        motion = capture.Motion()
        result = [motion.update(moving, instant, 2.5) for instant, moving in
                  [(0, False), (1, True), (2, False), (3, True), (5, False), (6, False), (7, False)]]
        self.assertEqual(result, [False, False, False, False, False, True, False])

    def test_implausible_reading_requires_review_and_retains_prediction(self):
        self.measure(0)
        self.measure(20000)
        self.assertEqual(self.session.state, "review")
        self.session.control(13)
        self.assertEqual(self.session.previous, 0)
        for key in "w115":
            self.session.control(ord(key))
        self.session.control(13)
        self.assertEqual(self.rows()[0]["ai_reading_g"], "20000")

    def test_units_and_bad_json(self):
        with patch.object(capture, "SCALE_UNIT", "kg"):
            self.assertEqual(capture.reading_of({"unit": "kg", "display_text": "0,115"}), 115)
            self.assertIsNone(capture.reading_of({"unit": "lb", "reading_g": 115}))
        self.measure(0)
        client = unittest.mock.Mock()
        client.models.generate_content.return_value.text = "{"
        with self.assertRaisesRegex(RuntimeError, "Invalid or empty"):
            capture.request(self.real_read_display, client, "mock", self.frame)
        self.assertEqual(client.models.generate_content.call_count, 1)
