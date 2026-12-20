"""WasteLens dashboard data layer.

Everything the dashboard computes lives here, without Streamlit, so it can be tested
directly: dataset selection, safe CSV reads, the menu, costs, the preparation estimate,
analytics tables and review-based accuracy.

Shared contract with the capture program (wastelens_test.py):
- WASTELENS_DATASET = live | demo (default live) selects data/live/ or data/demo/.
- Each dataset holds waste_log.csv, photos/, cooked.csv, review.csv and an optional menu.json.
- Capture publishes complete waste_log.csv snapshots under waste_log.csv.lock.
- The dashboard never writes waste_log.csv and never reads the legacy data/waste_log.csv.
"""
from __future__ import annotations

import csv
import io
import json
import math
import os
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from io import BytesIO
from pathlib import Path

import numpy as np
import pandas as pd
from filelock import FileLock, Timeout

ROOT = Path(__file__).resolve().parent
TEMPLATE_MENU = ROOT / "dishes.json"
DATASETS = ("live", "demo")
LOG_FIELDS = ["id", "time", "dish", "grams", "reading_g", "prev_reading_g", "ai_dish",
              "ai_reading_g", "confidence", "source", "display_text", "photo"]
COOKED_FIELDS = ["date", "dish", "portions"]
REVIEW_FIELDS = ["id", "true_dish", "true_reading_g", "checked_at"]
EXTRAS = ["plate waste (mixed)", "prep scraps", "unsure"]

SCALE_TOLERANCE_G = 5.0      # a scale reading passes within max(5 g, 2 % of the reference)
SCALE_TOLERANCE_REL = 0.02
PLANNING_BUFFER = 0.05       # suggested = ceil(average estimated eaten x 1.05)
MIN_REVIEWS = 10             # below this, accuracy carries a low-sample warning
MAX_TABLE_BYTES = 25 * 1024 * 1024
LOCK_TIMEOUT_S = 2.0
SERVICES = (("Lunch", 11, 16), ("Dinner", 17, 22))  # [start hour, end hour)
PHOTO_SUFFIXES = (".jpg", ".jpeg")


class DataError(Exception):
    """A file exists but cannot be used (wrong columns, too large, unreadable)."""


# ---------- datasets ----------

def selected_dataset(environ=None) -> str:
    env = os.environ if environ is None else environ
    name = env.get("WASTELENS_DATASET", "live")
    if name not in DATASETS:
        raise DataError(f"WASTELENS_DATASET must be 'live' or 'demo', not {name!r}.")
    return name


def data_root(environ=None) -> Path:
    """The data/ folder. WASTELENS_DATA_ROOT overrides it, for tests only."""
    env = os.environ if environ is None else environ
    override = env.get("WASTELENS_DATA_ROOT")
    return Path(override) if override else ROOT / "data"


@dataclass(frozen=True)
class Dataset:
    name: str
    root: Path

    @property
    def dir(self) -> Path:
        return self.root / self.name

    @property
    def log(self) -> Path:
        return self.dir / "waste_log.csv"

    @property
    def photos(self) -> Path:
        return self.dir / "photos"

    @property
    def cooked(self) -> Path:
        return self.dir / "cooked.csv"

    @property
    def review(self) -> Path:
        return self.dir / "review.csv"

    @property
    def menu(self) -> Path:
        return self.dir / "menu.json"

    @property
    def synthetic(self) -> bool:
        return self.name == "demo"

    @property
    def legacy_log(self) -> Path:
        return self.root / "waste_log.csv"


def lock_for(path: Path) -> FileLock:
    """The lock shared with capture: <file>.lock next to the file (waste_log.csv.lock)."""
    return FileLock(str(path) + ".lock", timeout=LOCK_TIMEOUT_S)


# ---------- safe file access ----------

def _read_bytes(path: Path, locked: bool) -> bytes:
    if not locked:
        return path.read_bytes()
    try:
        with lock_for(path):
            return path.read_bytes()
    except Timeout:
        # Writers replace the file atomically, so a read without the lock still sees a whole file.
        return path.read_bytes()


def read_table(path: Path, fields: list[str], locked: bool = True) -> tuple[pd.DataFrame, int]:
    """Read a CSV as strings. A missing file is an empty table.

    Returns (rows, skipped) where skipped counts malformed rows. Raises DataError when the
    file is too large, unreadable or lacks required columns.
    """
    empty = pd.DataFrame(columns=fields, dtype=object)
    if not path.exists():
        return empty, 0
    try:
        if path.stat().st_size > MAX_TABLE_BYTES:
            raise DataError(f"{path.name} is larger than {MAX_TABLE_BYTES // 2**20} MB; not loading it.")
        raw = _read_bytes(path, locked)
    except OSError as exc:
        raise DataError(f"Cannot read {path.name}: {exc}") from exc
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig", errors="replace")))
    header = next(reader, None)
    if not header:
        return empty, 0
    header = [h.strip() for h in header]
    missing = [f for f in fields if f not in header]
    if missing:
        raise DataError(f"{path.name} is missing columns: {', '.join(missing)}.")
    index = [header.index(f) for f in fields]
    rows, skipped = [], 0
    for record in reader:
        if not record or not any(cell.strip() for cell in record):
            continue
        if len(record) != len(header):
            skipped += 1
            continue
        rows.append([record[i].strip() for i in index])
    return pd.DataFrame(rows, columns=fields, dtype=object), skipped


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, suffix=".tmp") as out:
        staged = Path(out.name)
    try:
        staged.write_bytes(text.encode("utf-8"))
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def _csv_text(fields: list[str], rows: list[list]) -> str:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(fields)
    writer.writerows(rows)
    return buffer.getvalue()


def upsert_rows(path: Path, fields: list[str], keys: list[str], new_rows: list[list]) -> None:
    """Add or replace rows (matched on keys) in a dashboard-owned CSV, under its lock."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with lock_for(path):
        existing, _ = read_table(path, fields, locked=False)
        combined = pd.concat([existing, pd.DataFrame(new_rows, columns=fields, dtype=object)],
                             ignore_index=True)
        combined = combined.astype(str).drop_duplicates(keys, keep="last")
        atomic_write(path, _csv_text(fields, combined.values.tolist()))


def _number(value) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _plain(number: float):
    return int(number) if float(number).is_integer() else round(float(number), 6)


# ---------- menu ----------

@dataclass
class Menu:
    table: pd.DataFrame            # index: dish name; columns grams_per_portion, price_per_kg
    document: dict
    source: Path | None
    problems: list[str] = field(default_factory=list)

    @property
    def names(self) -> list[str]:
        return list(self.table.index)

    @property
    def currency(self) -> str:
        value = str(self.document.get("currency") or "UZS").strip().upper()
        return value if value.isalpha() and len(value) == 3 else "UZS"


def validate_dishes(dishes: list[dict]) -> list[str]:
    problems, seen = [], set()
    reserved = {e.lower() for e in EXTRAS}
    if not dishes:
        problems.append("The menu needs at least one dish.")
    for i, dish in enumerate(dishes, 1):
        name = str(dish.get("name") or "").strip()
        label = name or f"Row {i}"
        if not name:
            problems.append(f"Row {i}: the dish needs a name.")
        elif name.lower() in seen:
            problems.append(f"{name}: the name is used twice.")
        elif name.lower() in reserved:
            problems.append(f"{name}: this name is reserved for a waste category.")
        seen.add(name.lower())
        grams = _number(dish.get("grams_per_portion"))
        price = _number(dish.get("price_per_kg"))
        if grams is None or not 0 < grams <= 5000:
            problems.append(f"{label}: grams per portion must be a number above 0 and at most 5000.")
        if price is None or not 0 <= price <= 10_000_000:
            problems.append(f"{label}: cost per kg must be a number from 0 to 10 000 000.")
    return problems


def read_menu_file(path: Path) -> tuple[dict | None, list[str]]:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return None, [f"{path.name} cannot be read: {exc}"]
    if not isinstance(document, dict) or not isinstance(document.get("dishes"), list) \
            or not all(isinstance(d, dict) for d in document["dishes"]):
        return None, [f"{path.name} must contain a 'dishes' list of objects."]
    return document, validate_dishes(document["dishes"])


def _menu_table(dishes: list[dict]) -> pd.DataFrame:
    table = pd.DataFrame(
        [{"name": str(d["name"]).strip(), "grams_per_portion": float(d["grams_per_portion"]),
          "price_per_kg": float(d["price_per_kg"])} for d in dishes],
        columns=["name", "grams_per_portion", "price_per_kg"])
    return table.set_index("name")


def load_menu(dataset: Dataset, template: Path = TEMPLATE_MENU) -> Menu:
    """The dataset's menu.json if it is valid, otherwise the root dishes.json template."""
    problems = []
    for path in (dataset.menu, template):
        if path == dataset.menu and not path.exists():
            continue
        document, errors = read_menu_file(path)
        if document is not None and not errors:
            return Menu(_menu_table(document["dishes"]), document, path, problems)
        problems += [f"{path.name}: {e}" if not e.startswith(path.name) else e for e in errors]
    empty = pd.DataFrame(columns=["grams_per_portion", "price_per_kg"], dtype=float)
    empty.index.name = "name"
    return Menu(empty, {"dishes": []}, None, problems)


def save_menu(dataset: Dataset, rows: list[dict], loaded: Menu) -> list[str]:
    """Validate and save the menu to this dataset's menu.json only. Returns problems."""
    cleaned = []
    for row in rows:
        name = str(row.get("name") or "").strip()
        if not name and _number(row.get("grams_per_portion")) is None and _number(row.get("price_per_kg")) is None:
            continue  # an untouched empty row from the table editor
        cleaned.append({"name": name, "grams_per_portion": row.get("grams_per_portion"),
                        "price_per_kg": row.get("price_per_kg")})
    problems = validate_dishes(cleaned)
    if problems:
        return problems
    previous = {str(d.get("name", "")).strip(): d for d in loaded.document.get("dishes", [])}
    dishes = [{**previous.get(d["name"], {}), "name": d["name"],
               "grams_per_portion": _plain(_number(d["grams_per_portion"])),
               "price_per_kg": _plain(_number(d["price_per_kg"]))} for d in cleaned]
    document = {**loaded.document, "dishes": dishes}
    with lock_for(dataset.menu):
        if loaded.source == dataset.menu and dataset.menu.exists():
            current, _ = read_menu_file(dataset.menu)
            if current != loaded.document:
                return ["The menu was changed somewhere else since this page loaded. Reload and try again."]
        atomic_write(dataset.menu, json.dumps(document, ensure_ascii=False, indent=2) + "\n")
    return []


# ---------- events ----------

@dataclass
class Events:
    frame: pd.DataFrame
    skipped: int = 0
    error: str | None = None


def service_of(hour: int) -> str:
    for name, start, end in SERVICES:
        if start <= hour < end:
            return name
    return "Outside service hours"


def _timestamps(values: pd.Series) -> pd.Series:
    try:
        parsed = pd.to_datetime(values, errors="coerce", format="ISO8601")
    except (ValueError, TypeError):
        parsed = pd.to_datetime(values, errors="coerce", format="ISO8601", utc=True)
    if getattr(parsed.dt, "tz", None) is not None:
        parsed = parsed.dt.tz_convert("Asia/Tashkent").dt.tz_localize(None)
    return parsed


def apply_prices(frame: pd.DataFrame, menu: Menu) -> pd.DataFrame:
    prices = menu.table["price_per_kg"]
    fallback = float(prices.mean()) if len(prices) else float("nan")
    frame["price_estimated"] = ~frame["dish"].isin(prices.index)
    frame["price_per_kg"] = frame["dish"].map(prices).astype(float).fillna(fallback)
    frame["cost"] = frame["kg"] * frame["price_per_kg"]
    return frame


def prepare_events(raw: pd.DataFrame, menu: Menu, skipped: int = 0) -> tuple[pd.DataFrame, int]:
    frame = raw.copy()
    frame["timestamp"] = _timestamps(frame["time"])
    for column in ("grams", "reading_g", "prev_reading_g", "ai_reading_g", "confidence"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce").astype(float)
    grams = frame["grams"]
    valid = frame["timestamp"].notna() & grams.notna() & np.isfinite(grams.fillna(0)) \
        & (grams > 0) & (frame["id"].astype(str) != "")
    skipped += int((~valid).sum())
    frame = frame[valid].drop_duplicates("id", keep="last").copy()
    frame["dish"] = frame["dish"].astype(str).where(frame["dish"].astype(str) != "", "unsure")
    frame["ai_dish"] = frame["ai_dish"].astype(str)
    frame["date"] = frame["timestamp"].dt.strftime("%Y-%m-%d")
    frame["hour"] = frame["timestamp"].dt.hour.astype(int)
    frame["service"] = frame["hour"].map(service_of)
    frame["kg"] = frame["grams"] / 1000
    frame = apply_prices(frame, menu)
    return frame.sort_values("timestamp").reset_index(drop=True), skipped


def empty_events(menu: Menu) -> pd.DataFrame:
    return prepare_events(pd.DataFrame(columns=LOG_FIELDS, dtype=object), menu)[0]


def load_events(dataset: Dataset, menu: Menu) -> Events:
    try:
        raw, skipped = read_table(dataset.log, LOG_FIELDS)
    except DataError as exc:
        return Events(empty_events(menu), 0, str(exc))
    frame, skipped = prepare_events(raw, menu, skipped)
    return Events(frame, skipped)


# ---------- cooked portions and reviews ----------

def load_cooked(dataset: Dataset) -> tuple[pd.DataFrame, int, str | None]:
    try:
        raw, skipped = read_table(dataset.cooked, COOKED_FIELDS)
    except DataError as exc:
        return pd.DataFrame(columns=COOKED_FIELDS), 0, str(exc)
    frame = raw.copy()
    dates = pd.to_datetime(frame["date"], errors="coerce", format="%Y-%m-%d")
    portions = pd.to_numeric(frame["portions"], errors="coerce")
    valid = dates.notna() & portions.notna() & np.isfinite(portions.fillna(-1)) & (portions >= 0) \
        & (frame["dish"].astype(str) != "")
    skipped += int((~valid).sum())
    frame = frame[valid].copy()
    frame["date"] = dates[valid].dt.strftime("%Y-%m-%d")
    frame["portions"] = portions[valid].astype(float)
    frame = frame.drop_duplicates(["date", "dish"], keep="last").reset_index(drop=True)
    return frame, skipped, None


def save_cooked(dataset: Dataset, date: str, values: dict[str, int | None]) -> int:
    """Save entered portions for a date. None means 'not entered' and is not written."""
    rows = [[date, dish, str(int(v))] for dish, v in values.items() if v is not None]
    if rows:
        upsert_rows(dataset.cooked, COOKED_FIELDS, ["date", "dish"], rows)
    return len(rows)


def load_reviews(dataset: Dataset) -> tuple[pd.DataFrame, int, str | None]:
    try:
        raw, skipped = read_table(dataset.review, REVIEW_FIELDS)
    except DataError as exc:
        return pd.DataFrame(columns=REVIEW_FIELDS), 0, str(exc)
    frame = raw.copy()
    reading = pd.to_numeric(frame["true_reading_g"], errors="coerce")
    valid = reading.notna() & np.isfinite(reading.fillna(-1)) & (reading >= 0) \
        & (frame["id"].astype(str) != "") & (frame["true_dish"].astype(str) != "")
    skipped += int((~valid).sum())
    frame = frame[valid].copy()
    frame["true_reading_g"] = reading[valid].astype(float)
    return frame.drop_duplicates("id", keep="last").reset_index(drop=True), skipped, None


def save_review(dataset: Dataset, event_id: str, true_dish: str, true_reading_g: float,
                now: datetime) -> None:
    upsert_rows(dataset.review, REVIEW_FIELDS, ["id"],
                [[event_id, true_dish, str(_plain(float(true_reading_g))), now.isoformat(timespec="seconds")]])


# ---------- preparation estimate ----------

def plan_for(events: pd.DataFrame, cooked: pd.DataFrame, menu: Menu, date: str) -> pd.DataFrame:
    """One row per menu dish for the selected date.

    wasted portions = discarded g / grams per portion
    estimated eaten = cooked portions - wasted portions
    suggested       = ceil(average estimated eaten x 1.05) over service days up to `date`

    A day is used only if portions were entered AND the camera recorded at least one event
    that day (so a dish with no events that day is a confirmed zero, not a missing one).
    Days where waste exceeds cooked portions are flagged and left out.
    """
    observed = set(events["date"])
    waste = events.groupby(["date", "dish"])["grams"].sum().to_dict() if len(events) else {}
    rows = []
    for dish, item in menu.table.iterrows():
        grams_pp, price = float(item["grams_per_portion"]), float(item["price_per_kg"])
        cost_pp = grams_pp / 1000 * price
        history = cooked[(cooked["dish"] == dish) & (cooked["date"] <= date)]
        eaten_days, flagged, unobserved = [], 0, 0
        for day in history.itertuples():
            if day.date not in observed:
                unobserved += 1
                continue
            wasted = waste.get((day.date, dish), 0.0) / grams_pp
            if wasted > day.portions:
                flagged += 1
                continue
            eaten_days.append(day.portions - wasted)
        mean_eaten = sum(eaten_days) / len(eaten_days) if eaten_days else None
        suggested = math.ceil(round(mean_eaten * (1 + PLANNING_BUFFER), 9)) if eaten_days else None

        entered = history[history["date"] == date]["portions"]
        cooked_now = float(entered.iloc[-1]) if len(entered) else None
        wasted_g = waste.get((date, dish), 0.0) if date in observed else None
        wasted_pp = wasted_g / grams_pp if wasted_g is not None else None
        eaten = None
        if cooked_now is None:
            status = "No cooked portions entered"
        elif wasted_g is None:
            status = "No waste events recorded this day"
        elif wasted_pp > cooked_now:
            status = "Waste exceeds cooked portions: check the entries"
        else:
            status = "OK"
            eaten = cooked_now - wasted_pp
        potential_pp = potential_uzs = None
        if cooked_now is not None and suggested is not None:
            potential_pp = max(0, int(round(cooked_now)) - suggested)
            potential_uzs = potential_pp * cost_pp
        rows.append({
            "dish": dish, "cooked": cooked_now, "wasted_g": wasted_g, "wasted_portions": wasted_pp,
            "eaten": eaten, "mean_eaten": mean_eaten, "suggested": suggested,
            "days_used": len(eaten_days), "days_flagged": flagged, "days_unobserved": unobserved,
            "potential_portions": potential_pp, "potential_uzs": potential_uzs,
            "cost_per_portion": cost_pp, "status": status,
        })
    return pd.DataFrame(rows)


def top_recommendation(plan: pd.DataFrame) -> dict | None:
    if plan.empty:
        return None
    candidates = plan[plan["potential_uzs"].notna() & (plan["potential_uzs"] > 0)
                      & (plan["status"] == "OK")]
    if candidates.empty:
        return None
    return candidates.sort_values("potential_uzs", ascending=False).iloc[0].to_dict()


# ---------- analytics ----------

def by_dish(events: pd.DataFrame) -> pd.DataFrame:
    if events.empty:
        return pd.DataFrame(columns=["dish", "kg", "cost", "events", "price_estimated", "share"])
    table = events.groupby("dish", as_index=False).agg(
        kg=("kg", "sum"), cost=("cost", "sum"), events=("id", "count"),
        price_estimated=("price_estimated", "any"))
    total = table["cost"].sum()
    table["share"] = table["cost"] / total if total else np.nan
    return table.sort_values(["cost", "kg"], ascending=False).reset_index(drop=True)


def by_day(events: pd.DataFrame) -> pd.DataFrame:
    if events.empty:
        return pd.DataFrame(columns=["date", "kg", "cost", "events"])
    return events.groupby("date", as_index=False).agg(
        kg=("kg", "sum"), cost=("cost", "sum"), events=("id", "count")).sort_values("date")


def by_hour(events: pd.DataFrame) -> pd.DataFrame:
    if events.empty:
        return pd.DataFrame(columns=["hour", "service", "kg", "events"])
    return events.groupby(["hour", "service"], as_index=False).agg(
        kg=("kg", "sum"), events=("id", "count")).sort_values("hour")


def by_service(events: pd.DataFrame) -> pd.DataFrame:
    if events.empty:
        return pd.DataFrame(columns=["service", "kg", "cost", "events", "days"])
    table = events.groupby("service", as_index=False).agg(
        kg=("kg", "sum"), cost=("cost", "sum"), events=("id", "count"), days=("date", "nunique"))
    table["kg_per_day"] = table["kg"] / table["days"]
    return table.sort_values("kg", ascending=False)


def waste_per_serving(events: pd.DataFrame, cooked: pd.DataFrame, menu: Menu) -> pd.DataFrame:
    """Grams wasted per cooked portion, over days with both cooked entries and recorded events."""
    observed = set(events["date"])
    usable = cooked[cooked["date"].isin(observed) & cooked["dish"].isin(menu.names)]
    if usable.empty:
        return pd.DataFrame(columns=["dish", "days", "cooked", "wasted_g", "g_per_portion", "share"])
    waste = events.groupby(["date", "dish"])["grams"].sum()
    usable = usable.assign(wasted_g=[float(waste.get((d, n), 0.0)) for d, n in zip(usable["date"], usable["dish"])])
    table = usable.groupby("dish", as_index=False).agg(
        days=("date", "nunique"), cooked=("portions", "sum"), wasted_g=("wasted_g", "sum"))
    table = table[table["cooked"] > 0]
    table["g_per_portion"] = table["wasted_g"] / table["cooked"]
    table["share"] = table["g_per_portion"] / table["dish"].map(menu.table["grams_per_portion"])
    return table.sort_values("share", ascending=False).reset_index(drop=True)


def compare_days(events: pd.DataFrame, first: str, second: str) -> pd.DataFrame:
    chosen = events[events["date"].isin([first, second])]
    table = chosen.pivot_table(index="dish", columns="date", values="kg", aggfunc="sum", fill_value=0.0)
    for day in (first, second):
        if day not in table.columns:
            table[day] = 0.0
    table = table[[first, second]].reset_index()
    table["change"] = table[second] - table[first]
    return table.sort_values(second, ascending=False).reset_index(drop=True)


# ---------- accuracy ----------

def scale_passes(ai: pd.Series, truth: pd.Series) -> pd.Series:
    tolerance = np.maximum(SCALE_TOLERANCE_G, SCALE_TOLERANCE_REL * truth.abs())
    return ((ai - truth).abs() <= tolerance) & ai.notna()


def accuracy(events: pd.DataFrame, reviews: pd.DataFrame) -> dict:
    """Only events with an independent human review count. AI confidence is never used."""
    columns = ["id", "timestamp", "dish", "grams", "reading_g", "ai_dish", "ai_reading_g", "source", "photo"]
    merged = reviews.merge(events[columns], on="id", how="inner")
    result = {"n": len(merged), "orphans": len(reviews) - len(merged), "table": merged}
    if merged.empty:
        return result
    truth = merged["true_reading_g"].astype(float)
    ai = merged["ai_reading_g"].astype(float)
    error = (ai - truth).abs()
    dish_ok = merged["ai_dish"].fillna("").astype(str).eq(merged["true_dish"].astype(str))
    scale_ok = scale_passes(ai, truth)
    result.update({
        "dish_accuracy": float(dish_ok.mean()),
        "scale_accuracy": float(scale_ok.mean()),
        "dish_correct": int(dish_ok.sum()),
        "scale_correct": int(scale_ok.sum()),
        "mae_g": float(error[ai.notna()].mean()) if ai.notna().any() else None,
        "mae_n": int(ai.notna().sum()),
        "missing_ai_readings": int(ai.isna().sum()),
        "confusion": pd.crosstab(merged["true_dish"].rename("Verified dish"),
                                 merged["ai_dish"].replace("", "(none)").rename("AI dish")),
        "table": merged.assign(dish_ok=dish_ok, scale_ok=scale_ok, error_g=error),
    })
    return result


# ---------- photos ----------

def photo_file(dataset: Dataset, photo: str, event_id: str) -> Path | None:
    """The event's photo inside this dataset's photos/ folder, or None. Rejects any other path."""
    name = (photo or "").strip() or f"{event_id}.jpg"
    if Path(name).name != name or any(c in name for c in "\\/:") or not name.lower().endswith(PHOTO_SUFFIXES):
        return None
    folder = dataset.photos.resolve()
    path = (folder / name).resolve()
    return path if path.parent == folder and path.is_file() else None


def thumbnail(path: Path | None, size=(640, 400)) -> bytes | None:
    """JPEG bytes of a resized photo, or None if it is missing or cannot be decoded."""
    if path is None:
        return None
    try:
        from PIL import Image
        with Image.open(path) as image:
            image.load()
            image.thumbnail(size)
            buffer = BytesIO()
            image.convert("RGB").save(buffer, "JPEG", quality=85)
            return buffer.getvalue()
    except Exception:
        return None


# ---------- formatting ----------

def fmt_kg(kg) -> str:
    if kg is None or (isinstance(kg, float) and math.isnan(kg)):
        return "—"
    return f"{kg:,.3f} kg" if abs(kg) < 10 else f"{kg:,.1f} kg"


def fmt_uzs(amount) -> str:
    return fmt_money(amount, "UZS")


CURRENCY_SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£"}


def fmt_money(amount, currency: str = "UZS") -> str:
    """$1,234 / $12.40 for currencies with a symbol; 1 234 UZS otherwise."""
    if amount is None or (isinstance(amount, float) and math.isnan(amount)):
        return "—"
    symbol = CURRENCY_SYMBOLS.get(currency)
    if symbol:
        sign = "-" if amount < 0 else ""
        value = abs(amount)
        return f"{sign}{symbol}{value:,.2f}" if value < 100 else f"{sign}{symbol}{value:,.0f}"
    return f"{amount:,.0f}".replace(",", " ") + f" {currency}"


def fmt_g(grams) -> str:
    if grams is None or (isinstance(grams, float) and math.isnan(grams)):
        return "—"
    return f"{grams:,.0f}".replace(",", " ") + " g"


def fmt_pct(share) -> str:
    if share is None or (isinstance(share, float) and math.isnan(share)):
        return "—"
    return f"{share * 100:.0f}%"


def ago(moment: datetime, now: datetime) -> str:
    seconds = (now - moment).total_seconds()
    if seconds < 0:
        return "just now"
    if seconds < 90:
        return f"{int(seconds)} s ago"
    if seconds < 90 * 60:
        return f"{int(seconds // 60)} min ago"
    if seconds < 36 * 3600:
        return f"{seconds / 3600:.0f} h ago"
    return f"{seconds / 86400:.0f} days ago"
