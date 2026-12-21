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
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cv2
import numpy as np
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
    """Use the configured display unit; never infer a weight from the food."""
    unit = r.get("unit", SCALE_UNIT)
    if unit != SCALE_UNIT:
        return None
    text = r.get("display_text")
    if text is not None and not isinstance(text, str):
        return None
    digits = (text or "").strip().replace(",", ".")
    if digits:
        if not re.fullmatch(r"[0-9]+(?:[.][0-9]+)?", digits):
            return None
        value = float(digits.replace(".", "")) if unit == "g" else float(digits) * 1000
    else:
        value = r.get("reading_g")
    if type(value) not in (int, float) or not -1e12 <= value <= 1e12:
        return None
    return round(value)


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

def draw_boxes(frame, path, camera):
    boxes = {}
    for key, title in (("food", "Draw the FOOD box, then ENTER"),
                       ("display", "Draw the SCALE DISPLAY box, then ENTER")):
        x, y, w, h = cv2.selectROI(title, frame, showCrosshair=False)
        cv2.destroyWindow(title)
        if w == 0 or h == 0:
            sys.exit("No box drawn.")
        boxes[key] = [int(x), int(y), int(w), int(h)]
    boxes["camera"] = camera
    boxes["size"] = list(frame.shape[1::-1])
    path.write_text(json.dumps(boxes, indent=2))
    return boxes


def calibrated_boxes(frame, path, camera):
    try:
        boxes = json.loads(path.read_text())
        width, height = frame.shape[1::-1]
        if boxes["size"] != [width, height] or boxes["camera"] != camera:
            raise ValueError
        for key in ("food", "display"):
            x, y, w, h = boxes[key]
            if not all(type(n) is int for n in (x, y, w, h)) or not (
                0 <= x < x + w <= width and 0 <= y < y + h <= height
            ):
                raise ValueError
        return boxes
    except (OSError, ValueError, KeyError, TypeError):
        print("Select both boxes for this camera and resolution.")
        return draw_boxes(frame, path, camera)


def crop(frame, box):
    x, y, w, h = box
    return frame[y:y + h, x:x + w]


def jpeg(img):
    ok, encoded = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])
    if not ok:
        raise OSError("Could not encode capture photo")
    return encoded.tobytes()


# ---------- Gemini ----------

KEY_FILE = HERE / "gemini_key.txt"


def make_client():
    key = os.environ.get("GEMINI_API_KEY") or (KEY_FILE.read_text().strip() if KEY_FILE.exists() else "")
    if not key:
        sys.exit("Set GEMINI_API_KEY in PowerShell before starting capture.")
    from google import genai
    from google.genai import types
    # 30 s limit: a slow answer shows an error instead of freezing the camera window.
    options = types.HttpOptions(timeout=30_000, retry_options=types.HttpRetryOptions(attempts=1))
    return genai.Client(api_key=key, http_options=options)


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
If a hand, obstruction or mixed additions prevent attribution, use unsure.
2. Read the cumulative weight, never a visual weight estimate. If unreadable return null reading_g and empty display_text. Read the number on the scale display exactly as shown, and its unit. {scale_hint()}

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
Return null reading_g and empty display_text for an unreadable LCD. Read the number exactly as shown, and its unit. """ + scale_hint() + """
Answer with JSON only:
{"display_text": "<digits exactly as shown>", "unit": "g" | "kg" | "lb" | "unknown",
 "reading_g": <the reading in grams, or null if you cannot read it>}"""
    resp = client.models.generate_content(
        model=model,
        contents=[prompt, types.Part.from_bytes(data=jpeg(display), mime_type="image/jpeg")],
        config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0),
    )
    return json.loads(resp.text)


def scene_sample(roi):
    """Average sensor noise spatially and remove a uniform exposure offset."""
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    small = cv2.resize(gray, (32, 24), interpolation=cv2.INTER_AREA).astype("float32")
    return small - np.median(small)


class Motion:
    """A motion burst produces one trigger after the settling interval."""
    def __init__(self):
        self.last = None

    def update(self, moving, now, settle):
        if moving:
            self.last = now
        elif self.last is not None and now - self.last >= settle:
            self.last = None
            return True
        return False


def request_error(exc):
    code = getattr(exc, "code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    if code in (401, 403, 400):
        return False, "Check Gemini key, permissions and request settings"
    if code == 404:
        return False, "Check configured Gemini model"
    if code == 429:
        return True, "Gemini quota exceeded; wait before retry"
    if code in (408, 500, 502, 503, 504) or isinstance(exc, (TimeoutError, ConnectionError, OSError)) or any(
        cls.__name__ in ("TransportError", "TimeoutException") for cls in type(exc).__mro__
    ):
        return True, "Network or Gemini unavailable; check connection"
    return False, "Invalid or empty Gemini response; retry snapshot"


def request(call, *args):
    for attempt in range(2):
        try:
            result = call(*args)
            if not isinstance(result, dict) or not result:
                raise ValueError("Empty response")
            return result
        except Exception as exc:
            transient, message = request_error(exc)
            if attempt or not transient:
                raise RuntimeError(message) from None
            time.sleep(0.5)


@dataclass
class Snapshot:
    frame: object
    food: object
    display: object
    stamp: datetime
    event_id: str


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
        self.snapshot = None
        self.result = None
        self.changed = False
        self.verifying = False
        self.weight_tolerance = 2
        self.reconcile = False
        self.always_review = False
        self.duration = None
        self.last_saved = "-"
        self.ready()

    def ready(self):
        self.state = "ready"
        self.status = "READY - Add food" if self.previous is not None else "BASELINE - SPACE on settled scale"
        if self.scale_only:
            self.status = "READY - SPACE to read display"
        if self.reconcile:
            self.state = "reconcile"
            self.status = "RECONCILE - settle scene, SPACE to review outstanding delta"

    def trigger(self, frame, boxes):
        if self.state not in ("ready", "reconcile", "verify_wait"):
            return
        self.verifying = self.state == "verify_wait"
        image = frame.copy()
        image.setflags(write=False)
        food = crop(image, boxes["food"])
        display = cv2.resize(crop(image, boxes["display"]), None, fx=DISPLAY_ZOOM,
                             fy=DISPLAY_ZOOM, interpolation=cv2.INTER_CUBIC)
        display.setflags(write=False)
        stamp = datetime.now(timezone(timedelta(hours=5))).replace(tzinfo=None)
        self.snapshot = Snapshot(image, food, display, stamp, f"{stamp:%Y%m%d_%H%M%S}_{uuid4().hex}")
        self.reference = tuple(scene_sample(crop(image, boxes[k])) for k in ("food", "display"))
        self.changed = False
        self.result = None
        self.submit()

    def submit(self):
        snap = self.snapshot
        if self.scale_only or self.previous is None:
            args = (read_display, self.client, self.model, snap.display)
        else:
            args = (ask_gemini, self.client, self.model, self.before, snap.food, snap.display, self.categories)
        self.started = time.monotonic()
        self.pending = self.worker.submit(request, *args)
        self.state, self.status = "analyzing", "ANALYZING - Please wait"

    def observe(self, frame, boxes, threshold):
        if self.snapshot is None or self.scale_only:
            return
        current = tuple(scene_sample(crop(frame, boxes[k])) for k in ("food", "display"))
        self.changed = any(cv2.absdiff(a, b).mean() > threshold for a, b in zip(current, self.reference))

    def verify_when_settled(self, frame, boxes, threshold, settle, now):
        current = tuple(scene_sample(crop(frame, boxes[k])) for k in ("food", "display"))
        if self.settle_reference is None or any(
            cv2.absdiff(a, b).mean() > threshold for a, b in zip(current, self.settle_reference)
        ):
            self.settle_reference = current
            self.still_since = now
        elif now - self.still_since >= settle:
            if any(cv2.absdiff(a, b).mean() > threshold for a, b in zip(current, self.reference)):
                self.trigger(frame, boxes)
            else:
                self.ready()

    def poll(self):
        if self.pending is None or not self.pending.done():
            return
        self.duration = time.monotonic() - self.started
        try:
            self.result = self.pending.result()
        except RuntimeError as exc:
            self.state, self.status = "error", f"ERROR - {exc}. T retry / S skip"
        else:
            self.evaluate()
        finally:
            self.pending = None

    def evaluate(self):
        r = self.result
        self.ai_reading = reading_of(r)
        self.ai_dish = r.get("dish") if isinstance(r.get("dish"), str) else ""
        conf = r.get("confidence")
        self.conf = conf if type(conf) in (float, int) and math.isfinite(conf) and 0 <= conf <= 1 else None
        self.choice = self.ai_dish if self.ai_dish in self.categories else "unsure"
        if self.reconcile and "plate waste (mixed)" in self.categories:
            self.choice = "plate waste (mixed)"
        self.weight = "" if self.ai_reading is None else str(self.ai_reading)
        self.edited = False
        self.edit_weight = False
        classify = self.previous is not None and not self.scale_only
        if (classify and self.ai_reading is not None and 0 <= self.ai_reading <= 10000
                and abs(self.ai_reading - self.previous) <= self.weight_tolerance):
            self.commit_result()
            return
        review = self.ai_reading is None or not 0 <= self.ai_reading <= 10000 or (classify and (
            self.always_review or self.reconcile or self.ai_reading < self.previous or
            self.choice == "unsure" or self.conf is None or self.conf < MIN_CONFIDENCE))
        if review:
            self.state, self.status = "review", "REVIEW REQUIRED - Confirm result"
        else:
            self.commit_result()

    def commit_result(self):
        if not self.weight.isdigit() or not 0 <= int(self.weight) <= 10000:
            self.state, self.status = "review", "REVIEW REQUIRED - W: enter 0 to 10000 grams"
            return
        reading = int(self.weight)
        snap = self.snapshot
        if not self.scale_only and self.previous is not None and reading < self.previous - self.weight_tolerance:
            self.state, self.status = "review", "Scale decreased: W correct or B then Y to reset"
            return
        stamp = snap.stamp.isoformat(timespec="seconds")
        display_text = self.result.get("display_text")
        display_text = display_text if isinstance(display_text, str) else ""
        try:
            if self.scale_only:
                self.save(snap.display, {"time": stamp, "display_text": display_text,
                          "unit": self.result.get("unit", ""), "reading_g": reading,
                          "photo": f"display_{snap.event_id}.jpg"}, "scale_test.csv")
                self.last_saved = f"display {reading} g"
            elif self.previous is None:
                self.before, self.previous = snap.food, reading
                self.confirmed_frame = snap.frame
            elif reading > self.previous + self.weight_tolerance:
                grams = reading - self.previous
                self.save(snap.frame, {
                    "id": snap.event_id, "time": stamp, "dish": self.choice,
                    "grams": grams, "reading_g": reading, "prev_reading_g": self.previous,
                    "ai_dish": self.ai_dish, "ai_reading_g": self.ai_reading,
                    "confidence": self.conf, "source": "staff" if self.edited or self.state == "review" else "ai",
                    "display_text": display_text, "photo": snap.event_id + ".jpg",
                }, "waste_log.csv")
                self.before, self.previous = snap.food, reading
                self.confirmed_frame = snap.frame
                self.last_saved = f"{self.choice} +{grams} g"
        except (OSError, ValueError, cv2.error):
            self.state, self.status = "storage", "ERROR - check disk / CSV access. T retry save / S skip"
            return
        self.reconcile = False
        self.snapshot = None
        self.ready()
        if self.changed and not self.scale_only:
            if self.verifying:
                self.status = "READY - Further motion seen; SPACE to check settled scale"
            else:
                self.settle_reference = None
                self.state, self.status = "verify_wait", "Verifying - wait for the scale to settle"

    def control(self, key):
        if self.state == "reset":
            if key == ord("y"):
                self.snapshot = self.before = self.previous = None
                self.reconcile = False
                self.ready()
            elif key == ord("n"):
                self.state, self.status = self.prior_state
            return
        if self.state == "analyzing":
            return
        if key == ord("b"):
            self.prior_state = self.state, self.status
            self.state, self.status = "reset", "RESET discards outstanding delta. Y confirm / N cancel"
        elif key == ord("s") and self.snapshot:
            self.snapshot = None
            self.reconcile = self.previous is not None
            self.ready()
        elif key == ord("t") and self.state == "error":
            self.submit()
        elif key == ord("t") and self.state == "storage":
            self.commit_result()
        elif self.state == "review":
            if key == ord("w"):
                self.edit_weight, self.weight, self.edited = True, "", True
            elif self.edit_weight and 48 <= key <= 57 and len(self.weight) < 5:
                self.weight += chr(key)
            elif self.edit_weight and key in (8, 127):
                self.weight = self.weight[:-1]
            elif key == ord("c"):
                i = self.categories.index(self.choice) if self.choice in self.categories else -1
                self.choice = self.categories[(i + 1) % len(self.categories)]
                self.edited = True
            elif key in (10, 13):
                self.edited = True
                self.commit_result()

    def save(self, image, row, filename):
        photo = self.data / "photos" / row["photo"]
        encoded = jpeg(image)
        out = photo.open("xb")
        try:
            with out:
                out.write(encoded)
            log_throw(row, self.data / filename)
        except Exception:
            photo.unlink(missing_ok=True)
            raise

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
    ap.add_argument("--review-all", action="store_true", help="confirm every event before saving")
    ap.add_argument("--settle", type=float, default=STILL_SECONDS, help="seconds of stillness for auto")
    ap.add_argument("--motion", type=float, default=MOTION_LEVEL, help="mean pixel change threshold")
    ap.add_argument("--weight-tolerance", type=int, default=2, metavar="GRAMS",
                    help="ignore cumulative differences up to this many grams (default: 2)")
    args = ap.parse_args()
    if args.weight_tolerance < 0:
        ap.error("--weight-tolerance must be zero or greater")
    if not (0 < args.settle <= 60 and 0 < args.motion <= 255):
        ap.error("--settle must be in (0, 60] and --motion in (0, 255]")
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
    if not ok:
        cap.release()
        sys.exit("Camera disconnected before calibration. Reconnect and restart.")
    boxes = calibrated_boxes(frame, boxes_file, index)
    worker = ThreadPoolExecutor(max_workers=1)
    session = CaptureSession(worker, data, client, args.model, categories, args.scale_only)
    session.always_review = args.review_all
    session.weight_tolerance = args.weight_tolerance
    motion = Motion()
    prev_gray = None

    win = "WasteLens (SPACE throw, B new start, R boxes, Q quit)"
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                print("Camera disconnected. Keep the bin still and reconcile outstanding weight before restarting.")
                break
            if list(frame.shape[1::-1]) != boxes["size"]:
                print("Camera resolution changed. Restart and verify calibration and scale baseline.")
                break
            view = frame.copy()
            for key, color in (("food", (0, 200, 0)), ("display", (0, 160, 255))):
                x, y, w, h = boxes[key]
                cv2.rectangle(view, (x, y), (x + w, y + h), color, 2)
                cv2.putText(view, key, (x, y - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
            lines = [session.status, f"{data.name} | baseline {session.previous} g | last saved: {session.last_saved}",
                     f"Gemini: {session.duration:.1f}s" if session.duration is not None else "Gemini: waiting"]
            if session.state == "review":
                lines.append(f"AI: {session.ai_dish or '?'} | scale: {session.ai_reading} g")
                lines.extend([f"{session.choice} | {session.weight or '?'} g | C category, W type grams, ENTER accept, S skip",
                              str(session.result.get("what_i_see", ""))[:80]])
                # Show the original evidence alongside the live preview.
                thumb = cv2.resize(session.snapshot.frame, (view.shape[1] // 3, view.shape[0] // 3))
                view[-thumb.shape[0]:, -thumb.shape[1]:] = thumb
            elif args.auto and motion.last is not None and session.state == "ready":
                lines.append("AUTO - Waiting for motion to settle")
            for i, line in enumerate(lines):
                cv2.putText(view, line, (8, 24 + 24 * i), cv2.FONT_HERSHEY_SIMPLEX, .55, (255, 255, 255), 2)
            cv2.imshow(win, view)
            key = cv2.waitKey(30) & 0xff
            if key in (ord("q"), 27):
                break
            session.observe(frame, boxes, args.motion)
            if session.pending is not None:
                session.poll()
                prev_gray = None
                continue
            if session.state == "verify_wait" and key not in (ord("b"), ord(" ")):
                session.verify_when_settled(frame, boxes, args.motion, args.settle, time.monotonic())
                continue
            if session.state not in ("ready", "reconcile", "verify_wait") or key == ord("b"):
                session.control(key)
                continue
            food = crop(frame, boxes["food"])
            if args.auto and session.state == "ready" and (session.previous is not None or args.scale_only):
                gray = scene_sample(food)
                moving = prev_gray is not None and cv2.absdiff(gray, prev_gray).mean() > args.motion
                settled = motion.update(moving, time.monotonic(), args.settle)
                if settled and key == 255 and (args.scale_only or cv2.absdiff(gray, scene_sample(session.before)).mean() > args.motion):
                    key = ord(" ")
                prev_gray = gray
            if key == ord("r"):
                boxes = draw_boxes(frame, boxes_file, index)
                # Keep the weight and recrop the last confirmed full image when possible.
                if session.previous is not None:
                    session.before = crop(session.confirmed_frame, boxes["food"])
                    session.reconcile = True
                    session.ready()
                prev_gray = None
            elif key == ord(" "):
                motion = Motion()
                session.trigger(frame, boxes)

    finally:
        if session.snapshot is not None or session.reconcile:
            print(f"Unresolved capture. Last confirmed baseline: {session.previous} g. Check the log before restarting.")
        worker.shutdown(wait=False, cancel_futures=True)
        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
