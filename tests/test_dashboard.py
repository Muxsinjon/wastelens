"""Dashboard tests on isolated synthetic fixtures (never real data).

    py -3.13 -m unittest discover -s tests -v
"""
import csv
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import dashboard_core as core  # noqa: E402
import make_sample_data  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

TZ = timezone(timedelta(hours=5))
TODAY = datetime.now(TZ).date().isoformat()


def event(event_id, dish, grams, reading, *, time=None, ai_dish=None, ai_reading="same", source="ai", photo=None):
    stamp = time or f"{TODAY}T12:{int(event_id[-2:]) % 60:02d}:00"
    ai_reading = reading if ai_reading == "same" else ai_reading
    return {"id": event_id, "time": stamp, "dish": dish, "grams": grams, "reading_g": reading,
            "prev_reading_g": reading - grams, "ai_dish": ai_dish or dish,
            "ai_reading_g": "" if ai_reading is None else ai_reading, "confidence": 0.95, "source": source,
            "display_text": "" if ai_reading is None else ai_reading, "photo": photo or f"{event_id}.jpg"}


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wastelens-test-"))
        self.root = self.tmp / "data"
        self.saved_env = {k: os.environ.get(k) for k in ("WASTELENS_DATA_ROOT", "WASTELENS_DATASET")}
        os.environ["WASTELENS_DATA_ROOT"] = str(self.root)
        os.environ.pop("WASTELENS_DATASET", None)
        self.live = core.Dataset("live", self.root)
        self.demo = core.Dataset("demo", self.root)

    def tearDown(self):
        for key, value in self.saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_log(self, dataset, rows, append=False):
        dataset.dir.mkdir(parents=True, exist_ok=True)
        exists = dataset.log.exists() and append
        with dataset.log.open("a" if append else "w", newline="", encoding="utf-8") as out:
            writer = csv.DictWriter(out, fieldnames=core.LOG_FIELDS)
            if not exists:
                writer.writeheader()
            writer.writerows(rows)

    def write_photo(self, dataset, name, color="#777777"):
        from PIL import Image
        dataset.photos.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (64, 40), color).save(dataset.photos / name, "JPEG")

    def load(self, dataset):
        menu = core.load_menu(dataset)
        return menu, core.load_events(dataset, menu).frame

    def app(self, page=None, dataset=None):
        at = AppTest.from_file(str(ROOT / "dashboard.py"), default_timeout=60)
        at.run()
        if dataset:
            at.radio(key="dataset").set_value(dataset).run()
        if page:
            at.radio(key="page").set_value(page).run()
        return at

    def text(self, at):
        parts = [m.value for m in at.markdown] + [c.value for c in at.caption]
        parts += [e.value for e in at.info] + [e.value for e in at.warning] + [e.value for e in at.error]
        return "\n".join(str(p) for p in parts)


class Datasets(Fixture):
    def test_01_empty_live_dataset_renders_every_page(self):
        for page in ["Story", "Real", "Overview", "Preparation", "Analytics", "Review", "Accuracy", "Menu"]:
            with self.subTest(page=page):
                at = self.app(page)
                self.assertFalse(at.exception, at.exception)
                if page not in ("Story", "Real"):
                    self.assertIn("Real case</b>physical measurements", self.text(at))
        self.assertIn("No waste events recorded in the LIVE dataset yet", self.text(self.app("Overview")))

    def test_02_demo_generation_writes_only_data_demo(self):
        self.write_log(self.live, [event("20260101_120001", "rice", 115, 115)])
        self.root.mkdir(parents=True, exist_ok=True)
        legacy = self.root / "waste_log.csv"
        legacy.write_text("legacy mixed data\n", encoding="utf-8")
        live_before = self.live.log.read_bytes()
        before = {p for p in self.root.rglob("*")}
        make_sample_data.main([])
        after = {p for p in self.root.rglob("*")}
        self.assertTrue(all(p.is_relative_to(self.demo.dir) for p in after - before))
        self.assertEqual(self.live.log.read_bytes(), live_before)
        self.assertEqual(legacy.read_text(encoding="utf-8"), "legacy mixed data\n")
        for name in ("waste_log.csv", "cooked.csv", "review.csv"):
            self.assertTrue((self.demo.dir / name).exists())
        self.assertFalse(self.demo.menu.exists())

    def test_02b_generator_refuses_to_overwrite(self):
        make_sample_data.main([])
        with self.assertRaises(SystemExit):
            make_sample_data.main([])               # existing sample data, no --force
        make_sample_data.main(["--force"])          # unchanged generated data may be replaced
        with self.demo.log.open("a", encoding="utf-8") as out:
            out.write("20990101_000000,2099-01-01T00:00:00,rice,1,1,0,rice,1,1,ai,1,x.jpg\n")
        changed = self.demo.log.read_bytes()
        with self.assertRaises(SystemExit):
            make_sample_data.main(["--force"])      # a changed log is never overwritten
        self.assertEqual(self.demo.log.read_bytes(), changed)

    def test_02c_generator_refuses_unrelated_files(self):
        self.write_log(self.demo, [event("20260101_120001", "rice", 115, 115)])
        measured = self.demo.log.read_bytes()
        with self.assertRaises(SystemExit):
            make_sample_data.main(["--force"])
        self.assertEqual(self.demo.log.read_bytes(), measured)

    def test_story_page_renders_with_and_without_demo_data(self):
        at = self.app("Story")
        self.assertFalse(at.exception, at.exception)
        self.assertIn("make_sample_data.py", self.text(at))
        make_sample_data.main([])
        at = self.app("Story")
        self.assertFalse(at.exception, at.exception)
        page = "".join(str(h.proto.body) for h in at.get("html"))
        self.assertIn("IDEAL KITCHEN BIN", page)
        self.assertIn("Synthetic demo data", page)

    def test_story_never_uses_live_data(self):
        self.write_log(self.live, [event("20261220_120001", "rice", 115, 115)])
        at = self.app("Story", dataset="live")
        page = "".join(str(h.proto.body) for h in at.get("html"))
        self.assertNotIn("0.115 kg", page)
        self.assertIn("No demo data yet", page)

    def test_real_page_shows_only_live_measurements(self):
        make_sample_data.main([])
        at = self.app("Real", dataset="demo")
        self.assertFalse(at.exception, at.exception)
        page = "".join(str(h.proto.body) for h in at.get("html"))
        self.assertIn("No physical measurements yet", page)
        self.assertNotIn("IDEAL KITCHEN BIN", page)
        self.write_log(self.live, [event("20261220_120001", "rice", 115, 115)])
        at = self.app("Real", dataset="demo")
        page = "".join(str(h.proto.body) for h in at.get("html"))
        self.assertIn("rice, 115 g", page)
        self.assertIn("1 throw of real food", page)

    def test_template_menu_is_international_and_in_dollars(self):
        menu = core.load_menu(self.live)
        self.assertEqual(menu.currency, "USD")
        for dish in ("pasta", "sushi", "pizza", "burger", "rice"):
            self.assertIn(dish, menu.names)
        self.assertEqual(core.fmt_money(3.4567, "USD"), "$3.46")
        self.assertEqual(core.fmt_money(1234.4, "USD"), "$1,234")
        self.assertEqual(core.fmt_money(3450, "UZS"), "3 450 UZS")

    def test_invalid_dataset_name_is_an_error(self):
        os.environ["WASTELENS_DATASET"] = "../other"
        with self.assertRaises(core.DataError):
            core.selected_dataset()
        at = AppTest.from_file(str(ROOT / "dashboard.py"), default_timeout=60).run()
        self.assertFalse(at.exception)
        self.assertIn("must be 'live' or 'demo'", self.text(at))

    def test_legacy_mixed_log_is_never_read(self):
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / "waste_log.csv").open("w", newline="", encoding="utf-8") as out:
            writer = csv.DictWriter(out, fieldnames=core.LOG_FIELDS)
            writer.writeheader()
            writer.writerow(event("20260101_120001", "plov", 500, 500))
        menu, frame = self.load(self.live)
        self.assertTrue(frame.empty)
        at = self.app("Overview")
        self.assertIn("No waste events recorded in the LIVE dataset yet", self.text(at))
        self.assertIn("not used", self.text(at))

    def test_live_and_demo_are_never_combined(self):
        self.write_log(self.live, [event("20260101_120001", "rice", 115, 115)])
        self.write_log(self.demo, [event("20260101_120002", "plov", 900, 900)])
        self.assertEqual(self.load(self.live)[1]["grams"].tolist(), [115.0])
        self.assertEqual(self.load(self.demo)[1]["grams"].tolist(), [900.0])


class Overview(Fixture):
    def test_03_115_g_event_shows_as_0_115_kg(self):
        self.write_log(self.live, [event("20261220_120001", "rice", 115, 115)])
        menu, frame = self.load(self.live)
        self.assertAlmostEqual(frame["kg"].sum(), 0.115)
        self.assertEqual(core.fmt_kg(0.115), "0.115 kg")
        self.assertIn("0.115 kg", self.text(self.app("Overview")))

    def test_04_cost_uses_the_configured_price(self):
        self.write_log(self.live, [event("20261220_120001", "rice", 115, 115)])
        menu, frame = self.load(self.live)
        rice = float(menu.table.loc["rice", "price_per_kg"])
        self.assertAlmostEqual(frame["cost"].sum(), 0.115 * rice)
        self.assertFalse(frame["price_estimated"].any())
        self.live.menu.write_text(json.dumps({"dishes": [
            {"name": "rice", "grams_per_portion": 200, "price_per_kg": 30000}]}), encoding="utf-8")
        menu, frame = self.load(self.live)
        self.assertAlmostEqual(frame["cost"].sum(), 3450.0)
        self.assertIn("3 450 UZS", self.text(self.app("Overview")))

    def test_unknown_category_uses_labelled_average_price(self):
        self.write_log(self.live, [event("20261220_120001", "prep scraps", 115, 115)])
        menu, frame = self.load(self.live)
        self.assertTrue(frame["price_estimated"].all())
        self.assertAlmostEqual(frame["price_per_kg"].iloc[0], menu.table["price_per_kg"].mean())

    def test_05_new_event_appears_on_refresh(self):
        self.write_log(self.live, [event("20261220_120001", "rice", 115, 115)])
        at = self.app("Overview")
        self.assertIn("0.115 kg", self.text(at))
        self.write_log(self.live, [event("20261220_120502", "bread", 200, 315)], append=True)
        at.run()
        self.assertFalse(at.exception)
        self.assertIn("0.315 kg", self.text(at))

    def test_09_missing_and_corrupt_photos_are_handled(self):
        self.write_log(self.live, [event("20261220_120001", "rice", 115, 115),
                                   event("20261220_120102", "rice", 50, 165, photo="20261220_120102.jpg"),
                                   event("20261220_120203", "rice", 10, 175, photo="../../secret.jpg")])
        self.live.photos.mkdir(parents=True, exist_ok=True)
        (self.live.photos / "20261220_120102.jpg").write_bytes(b"not a jpeg")
        self.assertIsNone(core.photo_file(self.live, "../../secret.jpg", "x"))
        self.assertIsNone(core.photo_file(self.live, "C:evil.jpg", "x"))
        self.assertIsNone(core.photo_file(self.live, "20261220_120001.jpg", "x"))  # missing file
        self.assertIsNone(core.thumbnail(core.photo_file(self.live, "20261220_120102.jpg", "x")))
        self.write_photo(self.live, "20261220_120001.jpg")
        self.assertIsNotNone(core.thumbnail(core.photo_file(self.live, "20261220_120001.jpg", "x")))
        at = self.app("Overview")
        self.assertFalse(at.exception)
        self.assertIn("Photo unavailable", self.text(at))
        at = self.app("Review")
        self.assertFalse(at.exception)

    def test_malformed_rows_and_bad_numbers_are_skipped(self):
        self.write_log(self.live, [event("20261220_120001", "rice", 115, 115)])
        with self.live.log.open("a", encoding="utf-8") as out:
            out.write("broken,row\n")
            out.write("20261220_120002,not-a-time,rice,10,10,0,rice,10,0.9,ai,10,a.jpg\n")
            out.write("20261220_120003,2026-12-20T12:00:03,rice,abc,10,0,rice,10,0.9,ai,10,a.jpg\n")
            out.write("20261220_120004,2026-12-20T12:00:04,rice,-5,10,0,rice,10,0.9,ai,10,a.jpg\n")
        events = core.load_events(self.live, core.load_menu(self.live))
        self.assertEqual(len(events.frame), 1)
        self.assertEqual(events.skipped, 4)
        self.assertFalse(self.app("Overview").exception)

    def test_wrong_header_is_reported_not_crashing(self):
        self.live.dir.mkdir(parents=True)
        self.live.log.write_text("a,b,c\n1,2,3\n", encoding="utf-8")
        events = core.load_events(self.live, core.load_menu(self.live))
        self.assertIn("missing columns", events.error)
        at = self.app("Overview")
        self.assertFalse(at.exception)
        self.assertTrue(at.error)


class Preparation(Fixture):
    def setUp(self):
        super().setUp()
        self.live.dir.mkdir(parents=True)
        self.live.menu.write_text(json.dumps({"dishes": [
            {"name": "plov", "grams_per_portion": 350, "price_per_kg": 60000},
            {"name": "salad", "grams_per_portion": 150, "price_per_kg": 30000}]}), encoding="utf-8")

    def test_06_120_cooked_24_wasted_suggests_101(self):
        self.write_log(self.live, [event("20261220_120001", "plov", 24 * 350, 24 * 350)])
        core.save_cooked(self.live, TODAY, {"plov": 120, "salad": None})
        menu, frame = self.load(self.live)
        cooked, _, _ = core.load_cooked(self.live)
        row = core.plan_for(frame, cooked, menu, TODAY).set_index("dish").loc["plov"]
        self.assertAlmostEqual(row["wasted_portions"], 24)
        self.assertAlmostEqual(row["eaten"], 96)
        self.assertEqual(row["suggested"], 101)
        self.assertEqual(row["potential_portions"], 19)
        self.assertAlmostEqual(row["potential_uzs"], 19 * 0.35 * 60000)
        at = self.app("Overview")
        self.assertIn("Cook about 101 portions of plov next time, not 120", self.text(at))
        self.assertFalse(self.app("Preparation").exception)

    def test_07_missing_cooked_data_gives_no_savings(self):
        self.write_log(self.live, [event("20261220_120001", "plov", 24 * 350, 24 * 350)])
        menu, frame = self.load(self.live)
        cooked, _, _ = core.load_cooked(self.live)
        plan = core.plan_for(frame, cooked, menu, TODAY)
        self.assertTrue(plan["suggested"].isna().all())
        self.assertTrue(plan["potential_uzs"].isna().all())
        self.assertIsNone(core.top_recommendation(plan))
        self.assertIn("No recommendation yet", self.text(self.app("Overview")))

    def test_salad_entered_with_no_events_that_day_is_confirmed_zero(self):
        self.write_log(self.live, [event("20261220_120001", "plov", 700, 700)])
        core.save_cooked(self.live, TODAY, {"plov": 50, "salad": 40})
        menu, frame = self.load(self.live)
        cooked, _, _ = core.load_cooked(self.live)
        salad = core.plan_for(frame, cooked, menu, TODAY).set_index("dish").loc["salad"]
        self.assertEqual(salad["wasted_g"], 0)
        self.assertEqual(salad["suggested"], 42)      # ceil(40 x 1.05)
        self.assertEqual(salad["potential_portions"], 0)

    def test_unobserved_day_is_not_zero_waste(self):
        core.save_cooked(self.live, "2026-12-01", {"plov": 120})
        menu, frame = self.load(self.live)
        cooked, _, _ = core.load_cooked(self.live)
        row = core.plan_for(frame, cooked, menu, "2026-12-01").set_index("dish").loc["plov"]
        self.assertIsNone(row["wasted_g"])
        self.assertTrue(row["suggested"] is None or row["suggested"] != row["suggested"])
        self.assertEqual(row["days_unobserved"], 1)
        self.assertEqual(row["status"], "No waste events recorded this day")

    def test_waste_greater_than_cooked_never_gives_negative_demand(self):
        self.write_log(self.live, [event("20261220_120001", "plov", 20 * 350, 20 * 350)])
        core.save_cooked(self.live, TODAY, {"plov": 10})
        menu, frame = self.load(self.live)
        cooked, _, _ = core.load_cooked(self.live)
        row = core.plan_for(frame, cooked, menu, TODAY).set_index("dish").loc["plov"]
        self.assertTrue(row["eaten"] is None or row["eaten"] != row["eaten"])
        self.assertTrue(row["suggested"] is None or row["suggested"] != row["suggested"])
        self.assertEqual(row["days_flagged"], 1)
        self.assertIn("exceeds", row["status"])

    def test_suggestion_averages_several_days(self):
        self.write_log(self.live, [
            event("20261218_120001", "plov", 24 * 350, 24 * 350, time="2026-12-18T12:00:01"),
            event("20261219_120002", "plov", 10 * 350, 10 * 350, time="2026-12-19T12:00:02")])
        core.save_cooked(self.live, "2026-12-18", {"plov": 120})
        core.save_cooked(self.live, "2026-12-19", {"plov": 110})
        menu, frame = self.load(self.live)
        cooked, _, _ = core.load_cooked(self.live)
        row = core.plan_for(frame, cooked, menu, "2026-12-19").set_index("dish").loc["plov"]
        self.assertEqual(row["days_used"], 2)
        self.assertEqual(row["suggested"], 103)       # mean(96, 100) = 98 -> 102.9 -> 103


class Accuracy(Fixture):
    def setUp(self):
        super().setUp()
        self.write_log(self.live, [
            event("20261220_120001", "rice", 115, 115),
            event("20261220_120002", "plov", 200, 315, ai_dish="plov", ai_reading=300),
            event("20261220_120003", "rice", 50, 365, ai_reading=None),
            event("20261220_120004", "bread", 80, 445)])        # never reviewed

    def test_08_accuracy_uses_only_reviewed_events(self):
        menu, frame = self.load(self.live)
        reviews, _, _ = core.load_reviews(self.live)
        self.assertEqual(core.accuracy(frame, reviews)["n"], 0)   # AI decisions alone are not reviews
        now = datetime(2026, 12, 20, 15, 0)
        core.save_review(self.live, "20261220_120001", "rice", 115, now)
        core.save_review(self.live, "20261220_120002", "shurpa", 315, now)
        core.save_review(self.live, "20261220_120003", "rice", 365, now)
        core.save_review(self.live, "not-an-event", "rice", 1, now)
        reviews, _, _ = core.load_reviews(self.live)
        result = core.accuracy(frame, reviews)
        self.assertEqual(result["n"], 3)
        self.assertEqual(result["orphans"], 1)
        self.assertAlmostEqual(result["dish_accuracy"], 2 / 3)
        self.assertAlmostEqual(result["scale_accuracy"], 1 / 3)   # missing AI reading counts as a miss
        self.assertAlmostEqual(result["mae_g"], 7.5)              # (0 + 15) / 2 readings
        self.assertEqual(result["missing_ai_readings"], 1)
        at = self.app("Accuracy")
        self.assertFalse(at.exception)
        self.assertIn("Only 3 reviewed event(s)", self.text(at))

    def test_scale_tolerance_is_max_5_g_or_2_percent(self):
        import pandas as pd
        truth = pd.Series([100.0, 100.0, 1000.0, 1000.0, 100.0])
        ai = pd.Series([105.0, 106.0, 1020.0, 1021.0, float("nan")])
        self.assertEqual(core.scale_passes(ai, truth).tolist(), [True, False, True, False, False])

    def test_saving_a_review_again_replaces_it(self):
        now = datetime(2026, 12, 20, 15, 0)
        core.save_review(self.live, "20261220_120001", "plov", 100, now)
        core.save_review(self.live, "20261220_120001", "rice", 115, now)
        reviews, _, _ = core.load_reviews(self.live)
        self.assertEqual(reviews[["true_dish", "true_reading_g"]].values.tolist(), [["rice", 115.0]])


class Menu(Fixture):
    def test_10_menu_edits_stay_in_their_dataset(self):
        menu = core.load_menu(self.live)
        self.assertEqual(menu.source, core.TEMPLATE_MENU)
        rows = menu.table.reset_index().to_dict("records")
        rows[0]["price_per_kg"] = 99999
        self.assertEqual(core.save_menu(self.live, rows, menu), [])
        self.assertTrue(self.live.menu.exists())
        self.assertFalse(self.demo.menu.exists())
        self.assertEqual(core.load_menu(self.live).table.iloc[0]["price_per_kg"], 99999)
        self.assertEqual(core.load_menu(self.demo).source, core.TEMPLATE_MENU)
        template = json.loads(core.TEMPLATE_MENU.read_text(encoding="utf-8"))
        self.assertNotEqual(template["dishes"][0]["price_per_kg"], 99999)

    def test_menu_validation(self):
        menu = core.load_menu(self.live)
        bad = [{"name": "", "grams_per_portion": 100, "price_per_kg": 1},
               {"name": "plov", "grams_per_portion": 0, "price_per_kg": 1},
               {"name": "Plov", "grams_per_portion": 100, "price_per_kg": -1},
               {"name": "unsure", "grams_per_portion": 100, "price_per_kg": 1},
               {"name": "manti", "grams_per_portion": "abc", "price_per_kg": float("nan")}]
        problems = core.save_menu(self.live, bad, menu)
        self.assertGreaterEqual(len(problems), 6)
        self.assertFalse(self.live.menu.exists())
        self.assertEqual(core.save_menu(self.live, [], menu), ["The menu needs at least one dish."])

    def test_invalid_dataset_menu_falls_back_to_template_with_a_warning(self):
        self.live.dir.mkdir(parents=True)
        self.live.menu.write_text("{not json", encoding="utf-8")
        menu = core.load_menu(self.live)
        self.assertEqual(menu.source, core.TEMPLATE_MENU)
        self.assertTrue(menu.problems)
        at = self.app("Menu")
        self.assertFalse(at.exception)
        self.assertTrue(at.warning)

    def test_renamed_dish_keeps_history(self):
        self.write_log(self.live, [event("20261220_120001", "old pilaf", 300, 300)])
        menu, frame = self.load(self.live)
        self.assertEqual(frame["dish"].tolist(), ["old pilaf"])
        self.assertTrue(frame["price_estimated"].all())


class Contract(Fixture):
    def test_11_csv_schemas_are_unchanged(self):
        self.assertEqual(make_sample_data.FIELDS, core.LOG_FIELDS)
        self.assertEqual(core.LOG_FIELDS, ["id", "time", "dish", "grams", "reading_g", "prev_reading_g", "ai_dish",
                                           "ai_reading_g", "confidence", "source", "display_text", "photo"])
        core.save_cooked(self.live, TODAY, {"rice": 5})
        core.save_review(self.live, "x", "rice", 1, datetime(2026, 12, 20))
        with self.live.cooked.open(encoding="utf-8") as f:
            self.assertEqual(next(csv.reader(f)), ["date", "dish", "portions"])
        with self.live.review.open(encoding="utf-8") as f:
            self.assertEqual(next(csv.reader(f)), ["id", "true_dish", "true_reading_g", "checked_at"])
        make_sample_data.main([])
        with self.demo.log.open(encoding="utf-8") as f:
            self.assertEqual(next(csv.reader(f)), core.LOG_FIELDS)

    def test_dashboard_never_writes_the_capture_log(self):
        self.write_log(self.live, [event("20261220_120001", "rice", 115, 115)])
        before = self.live.log.read_bytes()
        for page in ["Story", "Real", "Overview", "Preparation", "Analytics", "Review", "Accuracy", "Menu"]:
            self.app(page)
        core.save_cooked(self.live, TODAY, {"rice": 5})
        core.save_review(self.live, "20261220_120001", "rice", 115, datetime(2026, 12, 20))
        self.assertEqual(self.live.log.read_bytes(), before)

    def test_reads_while_capture_holds_the_lock(self):
        self.write_log(self.live, [event("20261220_120001", "rice", 115, 115)])
        with core.lock_for(self.live.log):         # capture is mid-write (atomic replace)
            frame, _ = core.read_table(self.live.log, core.LOG_FIELDS)
        self.assertEqual(len(frame), 1)

    def test_12_all_original_functions_render_on_demo_data(self):
        make_sample_data.main([])
        for page in ["Story", "Real", "Overview", "Preparation", "Analytics", "Review", "Accuracy", "Menu"]:
            with self.subTest(page=page):
                at = self.app(page, dataset="demo")
                self.assertFalse(at.exception, at.exception)
                if page not in ("Story", "Real"):
                    self.assertIn("Ideal case</b>synthetic demonstration data", self.text(at))
        at = self.app("Accuracy", dataset="demo")
        self.assertIn("SYNTHETIC", self.text(at))


if __name__ == "__main__":
    unittest.main()
