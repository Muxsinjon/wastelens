"""Generate clearly labelled SYNTHETIC WasteLens data in data/demo/ only.

It never touches data/live/, the legacy data/waste_log.csv or data/demo/menu.json.
Every file it writes is recorded in data/demo/.sample-provenance.json; it refuses to overwrite
a file it did not make, or one that changed after it made it. --force only replaces files
that are still exactly as generated.

    py -3.13 make_sample_data.py          # first time
    py -3.13 make_sample_data.py --force  # regenerate unchanged sample data (dates move to today)
"""
import argparse
import csv
import hashlib
import io
import json
import math
import os
import random
import tempfile
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FIELDS = ["id", "time", "dish", "grams", "reading_g", "prev_reading_g", "ai_dish",
          "ai_reading_g", "confidence", "source", "display_text", "photo"]
COOKED_FIELDS = ["date", "dish", "portions"]
REVIEW_FIELDS = ["id", "true_dish", "true_reading_g", "checked_at"]
EXTRAS = ["plate waste (mixed)", "prep scraps", "unsure"]
TABLES = ("waste_log.csv", "cooked.csv", "review.csv")
PROVENANCE = ".sample-provenance.json"
TZ = timezone(timedelta(hours=5))
DAYS = 7
# Typical portions eaten per service day (synthetic). Unknown menu dishes get 50.
DEMAND = {"pasta": 95, "sushi": 45, "pizza": 70, "burger": 60, "curry": 55, "soup": 75, "salad": 60,
          "rice": 40, "bread": 140, "plov": 80}
WEIGHT = {"pasta": 5, "sushi": 2, "pizza": 4, "burger": 3, "curry": 3, "soup": 4, "salad": 3,
          "rice": 2, "bread": 3, "plov": 3}


def demo_dir() -> Path:
    root = Path(os.environ.get("WASTELENS_DATA_ROOT") or ROOT / "data")
    return root / "demo"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_atomic(path: Path, data: bytes) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, suffix=".tmp") as out:
        staged = Path(out.name)
    try:
        staged.write_bytes(data)
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def csv_bytes(fields, rows) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(fields)
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def recorded_hashes(folder: Path) -> dict:
    try:
        return json.loads((folder / PROVENANCE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def check_overwrite(folder: Path, planned: dict[str, bytes], force: bool) -> None:
    """Refuse to replace any file this tool did not make or that changed since."""
    record = recorded_hashes(folder)
    for relative, data in planned.items():
        path = folder / relative
        if not path.exists():
            continue
        current = path.read_bytes()
        if not force:
            if relative in TABLES or current != data:
                raise SystemExit(f"data/demo/{relative} already exists. Nothing was changed. "
                                 "Use --force to regenerate sample data that this tool made.")
            continue
        if current == data:
            continue
        if record.get(relative) != sha256(current):
            raise SystemExit(f"data/demo/{relative} was not made by this tool, or changed after it was "
                             "made. Nothing was changed; move it away first if it can go.")


def sample_photo(dish: str, grams: int, stamp: datetime) -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    def font(size):
        try:
            return ImageFont.load_default(size=size)
        except TypeError:  # Pillow < 10.1
            return ImageFont.load_default()

    image = Image.new("RGB", (640, 400), "#C9CEC8")
    draw = ImageDraw.Draw(image)
    draw.rectangle([0, 0, 640, 56], fill="#8A5A12")
    draw.text((320, 28), "SYNTHETIC SAMPLE - NOT A REAL PHOTO", anchor="mm", fill="white", font=font(24))
    draw.text((320, 190), dish, anchor="mm", fill="#16211B", font=font(48))
    draw.text((320, 250), f"{grams} g   {stamp:%Y-%m-%d %H:%M}", anchor="mm", fill="#3D4A42", font=font(26))
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=80)
    return buffer.getvalue()


def build(names: list[str], grams_pp: dict[str, float], now: datetime, rng: random.Random):
    today = now.date()
    events, cooked, reviews, photos = [], [], [], {}
    categories = names + EXTRAS
    weights = [WEIGHT.get(n, 2) for n in names] + [3, 2, 1]
    for offset in range(DAYS - 1, -1, -1):
        day = today - timedelta(days=offset)
        wasted = {n: 0 for n in names}
        for start_hour, window, throws in ((12, 9000, rng.randint(11, 16)), (18, 7200, rng.randint(7, 11))):
            reading = rng.randrange(0, 8)  # bin emptied before each service
            for seconds in sorted(rng.sample(range(window), throws)):
                stamp = datetime.combine(day, time(start_hour)) + timedelta(seconds=seconds)
                if stamp > now:
                    break  # no events in the future
                dish = rng.choices(categories, weights=weights)[0]
                grams = rng.randint(60, 380) if dish in EXTRAS else rng.randint(120, 820)
                previous, reading = reading, reading + grams
                if dish in wasted:
                    wasted[dish] += grams
                ai_dish, confidence, source, logged = dish, round(rng.uniform(0.8, 0.98), 2), "ai", dish
                roll = rng.random()
                if roll < 0.06:       # unsure, staff picked the right dish
                    ai_dish, confidence, source = "unsure", round(rng.uniform(0.3, 0.55), 2), "staff"
                elif roll < 0.12:     # confidently wrong, stays wrong in the log
                    ai_dish = rng.choice([c for c in categories if c != dish])
                    logged = ai_dish
                ai_reading = reading
                roll = rng.random()
                if roll < 0.04:
                    ai_reading = ""  # display not readable
                elif roll < 0.09:
                    ai_reading = reading + rng.choice([-200, -100, 100, 200])  # a misread digit
                key = stamp.strftime("%Y%m%d_%H%M%S")
                photo = f"{key}.jpg"
                photos[f"photos/{photo}"] = sample_photo(logged, grams, stamp)
                events.append([key, stamp.isoformat(), logged, grams, reading, previous, ai_dish,
                               ai_reading, confidence, source, ai_reading, photo])
                if rng.random() < 0.45:   # a person checked this one against the photo
                    checked = stamp + timedelta(minutes=rng.randint(30, 240))
                    reviews.append([key, dish, reading, checked.isoformat()])
        for name in names:
            eaten = DEMAND.get(name, 50) * rng.uniform(0.88, 1.12)
            cooked.append([day.isoformat(), name, math.ceil(eaten + wasted[name] / grams_pp[name])])
    return events, cooked, reviews, photos


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true",
                        help="replace sample files that this tool made and nobody changed")
    args = parser.parse_args(argv)
    menu = json.loads((ROOT / "dishes.json").read_text(encoding="utf-8"))["dishes"]
    names = [d["name"] for d in menu]
    grams_pp = {d["name"]: float(d["grams_per_portion"]) for d in menu}
    events, cooked, reviews, photos = build(names, grams_pp, datetime.now(TZ).replace(tzinfo=None),
                                            random.Random(335))

    planned = {
        "waste_log.csv": csv_bytes(FIELDS, events),
        "cooked.csv": csv_bytes(COOKED_FIELDS, cooked),
        "review.csv": csv_bytes(REVIEW_FIELDS, reviews),
        **photos,
    }
    folder = demo_dir()
    check_overwrite(folder, planned, args.force)
    (folder / "photos").mkdir(parents=True, exist_ok=True)
    record = recorded_hashes(folder)
    for relative, data in planned.items():
        write_atomic(folder / relative, data)
        record[relative] = sha256(data)
    write_atomic(folder / PROVENANCE, json.dumps(record, indent=1, sort_keys=True).encode("utf-8"))
    print(f"Synthetic sample data in {folder}: {len(events)} events over {DAYS} days, "
          f"{len(cooked)} cooked entries, {len(reviews)} reviews, {len(photos)} placeholder photos.")
    print("Open it with:  $env:WASTELENS_DATASET = 'demo'; py -3.13 -m streamlit run dashboard.py")


if __name__ == "__main__":
    main()
