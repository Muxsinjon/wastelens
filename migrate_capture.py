"""Copy operator-verified physical events from a stopped legacy checkout."""
import argparse
import csv
import hashlib
import io
import math
import os
import re
import tempfile
from pathlib import Path, PureWindowsPath

from filelock import FileLock
from PIL import Image

from wastelens_test import WASTE_FIELDS


def records(raw):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    if tuple(reader.fieldnames or ()) != WASTE_FIELDS:
        raise ValueError("Unexpected waste CSV header")
    rows = {}
    for row in reader:
        key = row["id"]
        if not key or key in rows or None in row or None in row.values():
            raise ValueError("Malformed row or duplicate event ID")
        rows[key] = row
    return rows


def sample_ids(source, raw):
    marker = source / ".sample-log.sha256"
    if not marker.exists():
        return set()
    expected = marker.read_text().strip()
    digest = hashlib.sha256()
    end = 0
    for line in raw.splitlines(keepends=True):
        digest.update(line)
        end += len(line)
        if digest.hexdigest() == expected:
            return set(records(raw[:end]))
    print("Sample hash does not match a complete prefix. Independently verify each selected ID.")
    return set()


def photo_name(row):
    name = row["photo"]
    if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*[.]jpe?g", name, re.I) or PureWindowsPath(name).is_reserved():
        raise ValueError(f"Unsafe JPEG filename for {row['id']}")
    return name


def regular_child(parent, name):
    path = parent / name
    if path.resolve() != parent.resolve() / name or path.is_symlink():
        raise ValueError(f"Linked paths are unsupported: {name}")
    return path


def migrate(source, dest, verified, apply=False):
    source, dest = source.resolve(), Path(os.path.abspath(dest))
    if dest != dest.resolve() or dest.name != "live" or dest == source or dest in source.parents:
        raise ValueError("Destination must be a distinct, unlinked live dataset directory")
    raw = regular_child(source, "waste_log.csv").read_bytes()
    old = records(raw)
    blocked = sample_ids(source, raw)
    if not verified or len(set(verified)) != len(verified):
        raise ValueError("Provide distinct independently verified IDs")
    photos = regular_child(source, "photos")
    target_photos = regular_child(dest, "photos")
    target = regular_child(dest, "waste_log.csv")
    selected = []
    for key in verified:
        if key not in old or key in blocked:
            raise ValueError(f"Unknown or generated event: {key}")
        row = old[key]
        grams, before, after = (float(row[k]) for k in ("grams", "prev_reading_g", "reading_g"))
        if not all(math.isfinite(n) for n in (grams, before, after)) or not (
            grams > 0 and after > before >= 0 and abs(after - before - grams) <= 1
        ):
            raise ValueError(f"Invalid cumulative measurement: {key}")
        name = photo_name(row)
        path = regular_child(photos, name)
        if not path.is_file():
            raise ValueError(f"Missing photo for {key}: {name}")
        with Image.open(path) as image:
            if image.format != "JPEG":
                raise ValueError(f"Expected JPEG: {name}")
            image.verify()
        selected.append((row, path, regular_child(target_photos, name)))

    def check_destination():
        existing = records(target.read_bytes()) if target.exists() else {}
        names = {row["photo"].casefold() for row in existing.values()}
        for row, _, photo in selected:
            if row["id"] in existing or photo.name.casefold() in names or photo.exists():
                raise ValueError(f"Duplicate ID or photo collision: {row['id']}")
            names.add(photo.name.casefold())
        return existing

    check_destination()
    if not apply:
        print(f"Dry run: {len(selected)} verified event(s) eligible")
        return
    target_photos.mkdir(parents=True, exist_ok=True)
    with FileLock(str(target) + ".lock", timeout=5):
        existing = check_destination()
        created = []
        with tempfile.NamedTemporaryFile(dir=dest, delete=False) as out:
            staged = Path(out.name)
        try:
            with staged.open("w", encoding="utf-8", newline="") as out:
                writer = csv.DictWriter(out, WASTE_FIELDS)
                writer.writeheader()
                writer.writerows(existing.values())
                for row, path, photo in selected:
                    with photo.open("xb") as image:
                        created.append(photo)
                        image.write(path.read_bytes())
                    writer.writerow(row)
            os.replace(staged, target)
        except Exception:
            for photo in created:
                photo.unlink(missing_ok=True)
            raise
        finally:
            staged.unlink(missing_ok=True)
    print(f"Imported {len(selected)} verified event(s)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--destination", required=True, type=Path)
    parser.add_argument("--verified-id", required=True, action="append")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    try:
        migrate(args.source, args.destination, args.verified_id, args.apply)
    except (ValueError, OSError, csv.Error) as exc:
        parser.exit(1, f"Migration stopped: {exc}\n")
