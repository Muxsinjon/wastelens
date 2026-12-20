"""WasteLens test: Orbbec Gemini 335L over the bin, digital scale in the same frame.

Each throw (press SPACE): compare BEFORE and AFTER photos of the container, ask Gemini
which dish is new and what the scale display says, then throw weight = new reading - previous.

Keys in the camera window:
  SPACE  record a throw (the first press only sets the starting photo and reading;
         with --auto it also happens by itself when motion in the food box stops)
  B      set a new starting point (after the bin was emptied or the scale re-zeroed)
  R      redraw the two boxes (food, scale display)
  Q/Esc  quit

Setup (use the python.org Python, `py -3.13`: the Microsoft Store Python can't open cameras):
  py -3.13 -m pip install -r requirements.txt
  $env:GEMINI_API_KEY = "..."        (free key: aistudio.google.com/apikey)
  py -3.13 wastelens_test.py          (or --list-cameras, --camera N; cam_check.py tests each camera)
"""

import argparse
import csv
import json
import math
import os
import re
import shutil
import sys
import tempfile
from uuid import uuid4
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import cv2
from filelock import FileLock

HERE = Path(__file__).resolve().parent
WASTE_FIELDS = ("id", "time", "dish", "grams", "reading_g", "prev_reading_g", "ai_dish",
                "ai_reading_g", "confidence", "source", "display_text", "photo")


def dataset_dir(root):
    name = os.environ.get("WASTELENS_DATASET", "live")
    if name not in ("live", "demo"):
        raise ValueError("WASTELENS_DATASET must be live or demo")
    directory = root / "data" / name
    (directory / "photos").mkdir(parents=True, exist_ok=True)
    return directory


DEFAULT_DISHES = "plov,shurpa,bread,salad,lagman,manti"
EXTRA = ["plate waste (mixed)", "prep scraps", "unsure"]
MIN_CONFIDENCE = 0.6
DISPLAY_ZOOM = 3
MOTION_LEVEL = 6.0    # --auto: mean grey-level change in the food box that counts as motion
STILL_SECONDS = 2.5   # --auto: how long it must stay still before capturing
SCALE_UNIT = "g"  # what the scale shows: "g" = whole grams, "kg" = kilograms with a decimal point


def scale_hint():
    seg = (" The digits are a seven-segment LCD: check each segment, because 6 and 8, 5 and 6, "
           "0 and 8 differ by one segment.")
    return _unit_hint() + seg


def _unit_hint():
    if SCALE_UNIT == "g":
        return ("This scale shows whole grams and has no decimal point: a dot you think you see "
                "between digits is a smudge or an unlit segment, so ignore it.")
    return "This scale shows kilograms with a decimal point."


def reading_of(r):
    """Grams from Gemini's answer. The digits it saw win over its own conversion:
    in grams mode every dot is dropped (62.1 -> 621), in kg mode the number is x1000."""
    text = str(r.get("display_text") or "").replace(",", ".")
    if SCALE_UNIT == "g":
        digits = re.sub(r"[^0-9]", "", text)
        if digits:
            return float(digits)
    else:
        num = re.sub(r"[^0-9.]", "", text)
        try:
            return float(num) * 1000
        except ValueError:
            pass
    g = r.get("reading_g")
    return float(g) if g is not None else None


# ---------- camera ----------

def camera_names():
    """DirectShow device names, in the same order OpenCV's CAP_DSHOW indexes them."""
    try:
        from pygrabber.dshow_graph import FilterGraph
        return FilterGraph().get_input_devices()
    except Exception:
        return []


def find_orbbec(names):
    for i, n in enumerate(names):
        if "orbbec" in n.lower() and "rgb" in n.lower():
            return i
    for i, n in enumerate(names):
        if "orbbec" in n.lower() and "depth" not in n.lower():
            return i
    return None


def open_camera(index):
    cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
    # The 335L colour stream tops out at 1280x800 over UVC; OpenCV picks the closest it offers.
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 800)
    if not cap.isOpened():
        sys.exit(f"Could not open camera {index}.")
    for _ in range(10):  # let auto exposure settle
        cap.read()
    ok, frame = cap.read()
    if not ok:
        sys.exit(f"Camera {index} opened but gave no picture. Is another app using it?")
    print(f"Camera {index}: {frame.shape[1]}x{frame.shape[0]}")
    return cap


# ---------- boxes ----------

def draw_boxes(frame, path):
    boxes = {}
    for key, title in (("food", "Draw the FOOD box, then ENTER"),
                       ("display", "Draw the SCALE DISPLAY box, then ENTER")):
        x, y, w, h = cv2.selectROI(title, frame, showCrosshair=False)
        cv2.destroyWindow(title)
        if w == 0 or h == 0:
            sys.exit("No box drawn.")
        boxes[key] = [int(x), int(y), int(w), int(h)]
    path.write_text(json.dumps(boxes, indent=2))
    return boxes


def crop(frame, box):
    x, y, w, h = box
    return frame[y:y + h, x:x + w]


def jpeg(img):
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()


# ---------- Gemini ----------

KEY_FILE = HERE / "gemini_key.txt"


def make_client():
    key = os.environ.get("GEMINI_API_KEY") or (KEY_FILE.read_text().strip() if KEY_FILE.exists() else "")
    if not key:
        key = input("Paste your Gemini API key (right-click to paste), then Enter: ").strip().strip('"')
        if not key:
            sys.exit("No key given.")
        KEY_FILE.write_text(key)
        print(f"Saved in {KEY_FILE.name}; you won't be asked again.")
    from google import genai
    from google.genai import types
    # 30 s limit: a slow answer shows an error instead of freezing the camera window.
    return genai.Client(api_key=key, http_options=types.HttpOptions(timeout=30_000))


def ask_gemini(client, model, before, after, display, categories):
    from google.genai import types
    prompt = f"""You see three images from a catering kitchen's food waste container.
Image 1: BEFORE, the container before this throw.
Image 2: AFTER, the container after this throw.
Image 3: DISPLAY, a zoomed crop of the digital scale's display, taken at the same moment as AFTER.

1. Look only at the food that is NEW in AFTER compared with BEFORE.
   Pick exactly one category from this list: {json.dumps(categories)}.
   "plate waste (mixed)" = several dishes scraped from plates together.
   "prep scraps" = peels, trimmings, raw scraps from cooking.
   "unsure" = you cannot tell which dish it is.
2. Read the number on the scale display exactly as shown, and its unit. {scale_hint()}

Answer with JSON only:
{{"dish": "<one category>", "confidence": <0..1>, "what_i_see": "<a few words>",
  "display_text": "<digits exactly as shown>", "unit": "g" | "kg" | "unknown",
  "reading_g": <the reading in grams, or null if you cannot read it>}}"""
    parts = [prompt] + [types.Part.from_bytes(data=jpeg(img), mime_type="image/jpeg")
                        for img in (before, after, display)]
    resp = client.models.generate_content(
        model=model, contents=parts,
        config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0),
    )
    return json.loads(resp.text)


def read_display(client, model, display):
    """Scale-only test: read just the display."""
    from google.genai import types
    prompt = """This is a zoomed photo of a digital scale's display.
Read the number exactly as shown, and its unit. """ + scale_hint() + """
Answer with JSON only:
{"display_text": "<digits exactly as shown>", "unit": "g" | "kg" | "lb" | "unknown",
 "reading_g": <the reading in grams, or null if you cannot read it>}"""
    resp = client.models.generate_content(
        model=model,
        contents=[prompt, types.Part.from_bytes(data=jpeg(display), mime_type="image/jpeg")],
        config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0),
    )
    return json.loads(resp.text)


# ---------- staff input (terminal) ----------

def pick_dish(categories, guess):
    print("\nWhich dish was it?")
    for i, c in enumerate(categories, 1):
        print(f"  {i}. {c}")
    while True:
        s = input(f"Number (Enter = {guess}): ").strip()
        if not s:
            return guess
        if s.isdigit() and 1 <= int(s) <= len(categories):
            return categories[int(s) - 1]


def type_reading():
    while True:
        s = input("Couldn't read the scale. Type the reading in grams: ").strip().replace(",", ".")
        try:
            return float(s)
        except ValueError:
            pass


# ---------- log ----------

def log_throw(row, path):
    fields = WASTE_FIELDS if path.name == "waste_log.csv" else tuple(row)
    if set(row) != set(fields):
        raise ValueError("Unexpected CSV columns")
    with FileLock(str(path) + ".lock", timeout=5):
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            staged = Path(tmp.name)
        try:
            existing = path.exists() and path.stat().st_size > 0
            if existing:
                with path.open(encoding="utf-8", newline="") as src:
                    if next(csv.reader(src), []) != list(fields):
                        raise ValueError(f"Unexpected header in {path.name}")
                shutil.copyfile(path, staged)
            with staged.open("a", newline="", encoding="utf-8") as out:
                writer = csv.DictWriter(out, fieldnames=fields)
                if not existing:
                    writer.writeheader()
                writer.writerow(row)
            os.replace(staged, path)
        finally:
            staged.unlink(missing_ok=True)


class CaptureSession:
    """Only the Gemini call runs off-thread. The preview loop owns all session state."""

    def __init__(self, worker, data, client, model, categories, scale_only=False):
        self.worker = worker
        self.data = data
        self.client = client
        self.model = model
        self.categories = categories
        self.scale_only = scale_only
        self.pending = None
        self.before = None
        self.previous = None
        self.total = {}
        self.status = "Ready: press SPACE to read display" if scale_only else "Ready: SPACE sets baseline"

    def trigger(self, frame, boxes):
        if self.pending is not None:
            return
        snapshot = frame.copy()
        snapshot.setflags(write=False)
        food = crop(snapshot, boxes["food"])
        display = cv2.resize(crop(snapshot, boxes["display"]), None, fx=DISPLAY_ZOOM,
                             fy=DISPLAY_ZOOM, interpolation=cv2.INTER_CUBIC)
        display.setflags(write=False)
        if self.scale_only:
            future = self.worker.submit(read_display, self.client, self.model, display)
        else:
            before = food if self.before is None else self.before
            future = self.worker.submit(ask_gemini, self.client, self.model, before, food,
                                        display, self.categories)
        self.pending = (future, snapshot, food, display, datetime.now())
        self.status = "Analyzing"

    def poll(self):
        if self.pending is None or not self.pending[0].done():
            return
        future, frame, food, display, stamp = self.pending
        try:
            result = future.result()
            self.finish(result, frame, food, display, stamp)
        except Exception as exc:
            self.status = "Error: see terminal, then retry with SPACE"
            print(f"Capture failed: {exc}")
        finally:
            self.pending = None
        print(self.status)

    def save(self, image, row, filename):
        photo = self.data / "photos" / row["photo"]
        with photo.open("xb") as out:
            try:
                out.write(jpeg(image))
            except Exception:
                out.close()
                photo.unlink(missing_ok=True)
                raise
        try:
            log_throw(row, self.data / filename)
        except Exception:
            photo.unlink(missing_ok=True)
            raise

    def finish(self, result, frame, food, display, stamp):
        ai_reading = reading_of(result)
        stamp_text = stamp.isoformat(timespec="seconds")
        event_id = f"{stamp:%Y%m%d_%H%M%S}_{uuid4().hex}"
        if self.scale_only:
            self.save(display, {"time": stamp_text, "display_text": result.get("display_text", ""),
                                "unit": result.get("unit", ""), "reading_g": ai_reading,
                                "photo": f"display_{event_id}.jpg"}, "scale_test.csv")
            self.status = f"Saved: display {ai_reading} g" if ai_reading is not None else "Saved: unreadable display"
            return

        reading = ai_reading if ai_reading is not None else type_reading()
        if not math.isfinite(reading):
            raise ValueError("Scale reading must be finite")
        if self.previous is None or reading <= self.previous:
            self.before, self.previous = food, reading
            self.status = f"Ready: baseline {reading:.0f} g"
            return

        grams = reading - self.previous
        ai_dish = result.get("dish", "unsure")
        confidence = float(result.get("confidence") or 0)
        dish, source = ai_dish, "ai"
        if dish not in self.categories or dish == "unsure" or confidence < MIN_CONFIDENCE:
            dish = pick_dish(self.categories, dish if dish in self.categories else "unsure")
            source = "staff"
        self.save(frame, {
            "id": event_id, "time": stamp_text, "dish": dish,
            "grams": round(grams), "reading_g": round(reading), "prev_reading_g": round(self.previous),
            "ai_dish": ai_dish, "ai_reading_g": "" if ai_reading is None else round(ai_reading),
            "confidence": round(confidence, 2), "source": source,
            "display_text": result.get("display_text", ""), "photo": event_id + ".jpg",
        }, "waste_log.csv")
        self.before, self.previous = food, reading
        self.total[dish] = self.total.get(dish, 0) + grams
        self.status = f"Saved: {dish} {grams:.0f} g (session {self.total[dish]:.0f} g)"


# ---------- main ----------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--camera", type=int, help="camera number (default: the Orbbec RGB camera)")
    ap.add_argument("--list-cameras", action="store_true")
    ap.add_argument("--dishes", help="today's dishes, comma separated (default: dishes.json)")
    ap.add_argument("--scale-only", action="store_true",
                    help="test mode: SPACE reads only the scale display (log in the selected dataset)")
    ap.add_argument("--model",default=os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite"))
    ap.add_argument("--auto", action="store_true",
                    help="hands-free: capture when motion in the food box stops (SPACE still works)")
    ap.add_argument("--scale-unit",choices=["g", "kg"], default="g",
                    help="what the scale display shows (default g, whole grams)")
    args = ap.parse_args()
    global SCALE_UNIT
    SCALE_UNIT = args.scale_unit

    names = camera_names()
    if args.list_cameras:
        for i, n in enumerate(names):
            print(f"{i}: {n}")
        if not names:
            print("No names (pip install pygrabber). Try --camera 0, 1, 2 ...")
        return

    index = args.camera if args.camera is not None else find_orbbec(names)
    if index is None:
        sys.exit("Orbbec RGB camera not found. Run with --list-cameras, then --camera N.")
    print(f"Using camera {index}: {names[index] if index < len(names) else '?'}")

    data = dataset_dir(HERE)
    menu = data / "menu.json"
    if not menu.exists():
        menu = HERE / "dishes.json"
    boxes_file = data / "wastelens_boxes.json"
    previous_boxes = boxes_file if boxes_file.exists() else HERE / "wastelens_boxes.json"
    if args.dishes:
        dishes = [d.strip() for d in args.dishes.split(",") if d.strip()]
    elif menu.exists():
        dishes = [d["name"] for d in json.loads(menu.read_text(encoding="utf-8"))["dishes"]]
    else:
        dishes = DEFAULT_DISHES.split(",")
    categories = dishes + EXTRA
    print("Dishes:", ", ".join(categories))
    client = make_client()
    cap = open_camera(index)

    ok, frame = cap.read()
    boxes = json.loads(previous_boxes.read_text()) if previous_boxes.exists() else draw_boxes(frame, boxes_file)

    worker = ThreadPoolExecutor(max_workers=1)
    session = CaptureSession(worker, data, client, args.model, categories, args.scale_only)
    prev_gray, moving, last_motion = None, False, 0.0  # --auto: motion in the food box

    win = "WasteLens (SPACE throw, B new start, R boxes, Q quit)"
    while True:
        ok, frame = cap.read()
        if not ok:
            print("Lost the camera picture.")
            break
        view = frame.copy()
        for key, color in (("food", (0, 200, 0)), ("display", (0, 160, 255))):
            x, y, w, h = boxes[key]
            cv2.rectangle(view, (x, y), (x + w, y + h), color, 2)
            cv2.putText(view, key, (x, y - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
        cv2.putText(view, session.status, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
        if args.auto:
            cv2.putText(view, "AUTO: motion, waiting to settle" if moving else "AUTO",
                        (10, view.shape[0] - 15), cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                        (0, 200, 255) if moving else (0, 200, 0), 2)
        cv2.imshow(win, view)
        key = cv2.waitKey(30) & 0xFF

        if key in (ord("q"), 27):
            break
        if session.pending is not None:
            session.poll()
            continue

        if args.auto:
            # Something moved in the food box, then all is still for STILL_SECONDS
            # (the scale has settled too): capture as if SPACE was pressed.
            g = cv2.GaussianBlur(cv2.cvtColor(crop(frame, boxes["food"]), cv2.COLOR_BGR2GRAY), (21, 21), 0)
            if prev_gray is not None and prev_gray.shape == g.shape:
                if cv2.absdiff(g, prev_gray).mean() > MOTION_LEVEL:
                    moving, last_motion = True, time.time()
                elif moving and time.time() - last_motion > STILL_SECONDS:
                    moving = False
                    key = ord(" ")
            prev_gray = g

        if key == ord("r"):
            boxes = draw_boxes(frame, boxes_file)
        elif key == ord("b"):
            session.before, session.previous = None, None
            session.status = "Ready: SPACE sets a new baseline"
        elif key == ord(" "):
            prev_gray, moving = None, False
            try:
                session.trigger(frame, boxes)
            except Exception as exc:
                print(f"Capture failed: {exc}")
                session.status = "Error: check boxes and retry"

    worker.shutdown(wait=False, cancel_futures=True)
    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
