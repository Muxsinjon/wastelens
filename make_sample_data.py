"""Generate three days of fictional WasteLens measurements."""
import argparse
import csv
import hashlib
import io
import json
import random
import tempfile
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
FIELDS = "id time dish grams reading_g prev_reading_g ai_dish ai_reading_g confidence source display_text photo".split()
EXTRAS = ["plate waste (mixed)", "prep scraps", "unsure"]


def generate(force=False):
    data = ROOT / "data"
    photos = data / "photos"
    log = data / "waste_log.csv"
    marker = data / ".sample-log.sha256"
    original = log.read_bytes() if log.exists() else None
    if original is not None and not (
        force and marker.exists() and hashlib.sha256(original).hexdigest() == marker.read_text()
    ):
        raise SystemExit("Existing log preserved. --force only replaces an unchanged generated log.")
    names = [dish["name"] for dish in json.loads((ROOT / "dishes.json").read_text("utf-8"))["dishes"]]
    rng = random.Random(335)
    today = datetime.now(timezone(timedelta(hours=5))).date()
    photos.mkdir(parents=True, exist_ok=True)
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(FIELDS)
    for offset in (2, 1, 0):
        day = today - timedelta(days=offset)
        dishes = rng.choices(names, weights=[8 if n in ("plov", "shurpa") else 1 for n in names], k=22) + EXTRAS
        rng.shuffle(dishes)
        moments = [(12, s) for s in sorted(rng.sample(range(9000), 15))]
        moments += [(18, s) for s in sorted(rng.sample(range(7200), 10))]
        for i, ((hour, seconds), dish) in enumerate(zip(moments, dishes)):
            if i in (0, 15):
                reading = rng.randrange(10)
            stamp = datetime.combine(day, time(hour)) + timedelta(seconds=seconds)
            key = stamp.strftime("%Y%m%d_%H%M%S")
            grams = rng.randint(60, 550)
            previous = reading
            reading += grams
            ai = dish if i % 7 else rng.choice([n for n in names + EXTRAS if n != dish])
            ai_reading = "" if i == 8 else reading + (20 if i == 4 else 0)
            photo = photos / f"{key}.jpg"
            image = Image.new("RGB", (480, 270), "#b8b8b8")
            ImageDraw.Draw(image).text((240, 135), dish, anchor="mm", fill="black")
            encoded = io.BytesIO()
            image.save(encoded, format="JPEG")
            if photo.exists():
                if photo.read_bytes() != encoded.getvalue():
                    raise SystemExit(f"Existing photo preserved: {photo.name}")
            else:
                with photo.open("xb") as out:
                    out.write(encoded.getvalue())
            writer.writerow([key, stamp.isoformat(), dish, grams, reading, previous, ai,
                             ai_reading, 0.95 if ai == dish else 0.52,
                             "ai" if ai == dish else "staff", ai_reading, photo.name])
    payload = buffer.getvalue().encode("utf-8")
    if original is not None:
        if log.read_bytes() != original:
            raise SystemExit("Log changed during generation. Keeping existing measurements.")
        if original != payload:
            with tempfile.NamedTemporaryFile(dir=data, delete=False) as out:
                out.write(payload)
            Path(out.name).replace(log)
    else:
        with log.open("xb") as out:
            out.write(payload)
    marker.write_text(hashlib.sha256(payload).hexdigest())
    print("75 sample throws available in data/waste_log.csv")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="Regenerate a verified sample log")
    generate(parser.parse_args().force)
