# WasteLens

Catering kitchens know they throw cooked food away, but not which dish, how much, or what it cost, so tomorrow's
batch is another guess. WasteLens puts a camera over the waste bin, which stands on an ordinary digital scale.
For each throw it records the dish and its weight, then shows the kitchen the waste in kilograms and money and
suggests how many portions to cook next time.

**Measure of success:** kilograms of cooked food wasted per day, before and after the kitchen acts on a suggestion.

Built for Arbiter Hacks V1, Theme Track "Rethinking Waste". This is a prototype: see [Physical verification](#physical-verification)
for what has actually been measured.

![The story page: the ideal case, on synthetic demo data](docs/screenshots/00-story-hero.jpg)

![Today page on synthetic demo data](docs/screenshots/01-overview.jpg)

## Architecture

```text
 Camera over the bin ─┐
 Scale display ───────┴─► wastelens_test.py ──► Gemini (dish + scale digits, JSON)
                           (capture, Codex)           │
                                                      ▼
                     data/<dataset>/waste_log.csv  +  photos/          (append only, file lock)
                                                      │ read only
 dishes.json (menu template) ─► data/<dataset>/menu.json
                                                      ▼
                                   dashboard.py + dashboard_core.py
                                                      │ writes
                                   data/<dataset>/cooked.csv, review.csv, menu.json
```

- **Capture** (`wastelens_test.py`) compares the bin before and after each throw. Weight of a throw = new scale reading − previous reading.
- **Dashboard** (`dashboard.py`, Streamlit) never writes the capture log. It reads a complete snapshot under `waste_log.csv.lock`.
- **Data layer** (`dashboard_core.py`) holds the calculations, so they can be tested without a browser.

## Hardware

- A camera above the bin. We used an Orbbec Gemini 335L as an RGB camera, and a general USB webcam (1280×720).
- Any digital scale with a display the camera can see. We used an SF-400 kitchen scale. Reading the display means
  no wiring and no load cell.
- A Windows laptop.

## Gemini

Capture sends the before photo, the after photo, a crop of the scale display and the menu to Google Gemini
(`gemini-3.5-flash-lite`, 30 s timeout). Gemini answers in JSON with the dish, its confidence and the digits it
sees. When it is unsure, staff choose the dish or type the reading. The AI's confidence is shown, but it is not
accuracy. Accuracy comes only from human reviews (see the Accuracy page).

Gemini is a general vision model. WasteLens trains no model of its own and makes no machine-learning predictions;
the portion suggestion is plain arithmetic.

## Windows setup

Install Python 3.13 from python.org. The Microsoft Store Python can't open cameras. Then, in the repository folder, run:

```powershell
py -3.13 -m pip install -r requirements.txt
```

## Capture: manual and automatic

Full steps are in [docs/CAPTURE.md](docs/CAPTURE.md) (calibration, keys, retries, `--auto`, `--scale-only`). In short:

```powershell
$env:WASTELENS_DATASET = 'live'
py -3.13 wastelens_test.py --list-cameras
py -3.13 wastelens_test.py --camera 1          # SPACE after each throw
py -3.13 wastelens_test.py --camera 1 --auto   # captures when the bin is still for 2.5 s
```

## Dashboard

```powershell
$env:WASTELENS_DATASET = 'live'      # or 'demo'
py -3.13 -m streamlit run dashboard.py
```

The dashboard needs no camera or API key. It starts on the dataset named by `WASTELENS_DATASET` (default `live`),
and the sidebar can switch between the two: "Ideal case" is the demo dataset, "Real case" is the live one. Its
pages (the sidebar names in brackets):

| Page | What it answers |
| --- | --- |
| Story (The story) | A short scroll that opens the dashboard: why kitchen waste matters (UNEP Food Waste Index Report 2024), how WasteLens works, and one day of the ideal kitchen printed as a receipt. Always uses the demo dataset. Stock videos are hot-linked from Pexels (free licence). |
| Real (The real kitchen) | The real case: our own footage of leftovers in a canteen after lunch (`media/real/`, muted, played from the page), then every throw in `data/live/` with its photo, what Gemini read and the receipt. Always uses the live dataset. |
| Overview (Today) | How much was wasted on a date, what it cost, which dishes, and the one change worth making next. Turn on "Auto-refresh every 5 s" during a service. |
| Preparation (Cook less) | Enter portions cooked; see estimated eaten and suggested portions per dish. |
| Analytics (Trends) | Cost ranking, daily trend, time of day, lunch vs dinner, waste per cooked portion, compare two days. |
| Review (Check throws) | A person checks an event against its photo. Their values become the reference for accuracy. |
| Accuracy | Dish accuracy, scale accuracy, mean reading error and a confusion matrix, from reviewed events only. |
| Menu | Dish names, grams per portion and estimated cost per kg, saved per dataset. |

**Suggested portions.** For each dish and each recorded day, wasted portions = grams thrown away ÷ grams per
portion, and eaten = cooked − wasted. The suggestion is the average eaten over those days, plus 5 %, rounded up:
120 cooked and 24 wasted gives 96 eaten, so cook 101. A day counts only if cooked portions were entered and the
scale recorded at least one event that day: a day without events is unknown, not zero waste. A day where waste
exceeds cooked is flagged and left out. Without cooked portions there is no suggestion and no saving.
The saving shown is an estimate (cooked − suggested, at the menu cost), not a measured result.

**Costs.** Dishes use the menu's estimated cost per kg. Plate waste, prep scraps, "unsure" and old dish names are
costed at the menu's average price per kg and marked as estimates. The template menu (`dishes.json`) lists
well-known international dishes with example costs in USD; its `currency` field sets how money is shown (UZS if
missing). The prices are placeholders: set the kitchen's own on the Menu page.

## Datasets: live and demo

| Dataset | Folder | Contents |
| --- | --- | --- |
| `live` | `data/live/` | Physical measurements only. Labelled **Real case: physical measurements**. |
| `demo` | `data/demo/` | Synthetic data from `make_sample_data.py`. Labelled **Ideal case: synthetic demonstration data**. |

Each folder holds `waste_log.csv`, `photos/`, `cooked.csv`, `review.csv` and an optional `menu.json` (otherwise
the root `dishes.json` template is used). The two are never combined. The old mixed `data/waste_log.csv` is
ignored; move verified physical records into `data/live/` by hand after checking where they came from.

To make demo data (7 days, lunch and dinner, simulated AI mistakes, placeholder photos marked "SYNTHETIC SAMPLE"):

```powershell
py -3.13 make_sample_data.py           # writes only data/demo/, refuses to overwrite
py -3.13 make_sample_data.py --force   # replaces it only if the files are still the ones it made
```

## Tests

```powershell
py -3.13 -m unittest discover -s tests -v
```

`tests/test_dashboard.py` runs the data layer and every page (with Streamlit's AppTest) on temporary synthetic
folders: empty data, the 115 g → 0.115 kg case, the 120/24 → 101 case, missing cooked data, waste above cooked,
accuracy from reviews only, missing and corrupt photos, menu isolation between datasets, the CSV schema, and the
capture lock.

## Physical verification

What has been measured on real hardware so far, one trial each:

| Setup | Item | Actual | Gemini read | Category | AI confidence | Response |
| --- | --- | --- | --- | --- | --- | --- |
| General webcam (index 1, 1280×720), SF-400 scale | whole raw carrot | 115 g | 115 g | prep scraps | 0.95 | 6.5 s |
| Orbbec Gemini 335L, digital scale | cooked rice | 277 g | 277 g | rice | 0.95 | not recorded |

The carrot event also appeared in the dashboard.

Two trials are not an accuracy figure. Accuracy will be reported from the Accuracy page once at least 10 live
events have been reviewed by a person.

## Limitations

- Mixed plate waste can't be split into dishes; it is logged as "plate waste (mixed)".
- Liquids poured down the drain are never weighed.
- Seven-segment displays can be misread (6 vs 8, a smudge as a decimal point); the capture prompt and review page
  exist for this.
- Suggestions need several recorded service days; with 2–4 weeks of data they become more reliable.
- Menu costs are estimates until the kitchen enters its own.
- One bin and one camera per station; the CSV files suit a single kitchen, not a chain.

## Roadmap

1. A 2–4 week trial in one kitchen, measuring kg wasted per day before and after.
2. A daily summary for the chef (for example on Telegram).
3. A load cell for scales whose display the camera can't read.
4. An offline model trained on reviewed photos, so photos don't leave the kitchen.

## Privacy and keys

- Get the kitchen's permission before capturing. Keep `data/live/`, its photos and operational records private;
  don't commit them.
- On Gemini's free tier, Google may use submitted photos to improve its products. A kitchen must agree to this,
  or use a paid tier.
- Keep the Gemini key out of the repository. The capture program reads it from `GEMINI_API_KEY` or a local,
  git-ignored `gemini_key.txt`.
