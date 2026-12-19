# WasteLens: brief for the dashboard

You are building the dashboard for WasteLens, a hackathon project (Arbiter Hacks V1, Theme Track
"Rethinking Waste"). **Deadline: Dec 21, 10:00 Tashkent time; aim to finish by the evening of Dec 20.**

**Repo:** https://github.com/Muxsinjon/wastelens (branch `main`; private until submission). Work on a
branch named `dashboard` and open a pull request into `main`; Muhsin merges it. Don't push to `main`.
`data/photos/` and `gemini_key.txt` are git-ignored on purpose; keep them out of every commit.

## What WasteLens is

A camera looks down at a catering kitchen's waste bin, which stands on a digital scale. Each time
food is thrown away, a Python script (already written, `wastelens_test.py`) photographs the bin,
asks Google Gemini which dish was thrown and what the scale display says, and logs one row:
which dish, how many grams. The dashboard turns those rows into what the kitchen needs:
how much of each dish is wasted, what it costs, and how many portions to cook next time.

## How the parts fit

```
Orbbec camera + scale ──► wastelens_test.py ──► data/waste_log.csv + data/photos/
                          (done, don't edit)            │
                                                        ▼
                     dishes.json (menu) ──────► dashboard.py (YOUR TASK, Streamlit)
                                                  │  writes data/cooked.csv
                                                  │  writes data/review.csv
```

The two programs never call each other. They share only the files below, so you can build and
test the dashboard without the camera, using sample data.

## Folder

```
wastelens/
  wastelens_test.py   capture script (owner: Muhsin, do not edit)
  cam_check.py        camera test (do not edit)
  dishes.json         the menu (read; the dashboard may offer to edit it)
  requirements.txt    add streamlit, pandas, plotly (or altair) here
  .gitignore          already ignores gemini_key.txt; keep it that way
  data/
    waste_log.csv     written by the capture script, one row per throw (READ ONLY for you)
    photos/<id>.jpg   full camera photo of each throw (READ ONLY)
    cooked.csv        written by the dashboard: portions cooked per dish per day
    review.csv        written by the dashboard: a person's check of each throw
  dashboard.py        YOUR TASK
  make_sample_data.py YOUR TASK (sample data so you can work without the camera)
  README.md           YOUR TASK
```

## Data contract (exact)

**`dishes.json`**
```json
{ "currency": "UZS",
  "dishes": [ { "name": "plov", "grams_per_portion": 350, "price_per_kg": 60000 }, ... ] }
```
Dishes now: plov, shurpa, bread, salad, lagman, manti, rice (plain, as a side). The numbers are
estimates. Always read the list from the file; dishes will be added.

**`data/waste_log.csv`**, UTF-8, header row, appended one row per throw:

| column | meaning |
| --- | --- |
| `id` | throw id, e.g. `20261220_131502`; the photo is `data/photos/<id>.jpg` |
| `time` | ISO time, local Tashkent, e.g. `2026-12-20T13:15:02` |
| `dish` | final dish: a name from dishes.json, or `plate waste (mixed)`, `prep scraps`, `unsure` |
| `grams` | grams thrown in this throw (always > 0) |
| `reading_g` | scale reading after the throw, grams |
| `prev_reading_g` | scale reading before the throw, grams |
| `ai_dish` | what Gemini said, before any staff correction |
| `ai_reading_g` | what Gemini read on the scale, grams; empty if it couldn't read it |
| `confidence` | Gemini's confidence, 0–1 |
| `source` | `ai` (Gemini's answer kept) or `staff` (a person picked the dish) |
| `display_text` | the digits Gemini saw on the display |
| `photo` | photo file name |

**`data/cooked.csv`** (you create it): `date,dish,portions` (one row per dish per day; a new
entry for the same date and dish replaces the old one).

**`data/review.csv`** (you create it): `id,true_dish,true_reading_g,checked_at` (one row per
reviewed throw; re-reviewing replaces).

## Task 1: sample data (do this first)

`make_sample_data.py` writes a realistic `data/waste_log.csv` for 3 days, about 25 throws a day,
lunch 12:00–14:30 and dinner 18:00–20:00, plov and shurpa wasted most, a few `plate waste (mixed)`,
`prep scraps` and `unsure`, about 85 % of `ai_dish` equal to `dish`, scale readings that rise during
a day and reset to near 0 when the bin is emptied, and a gray placeholder JPG per row in
`data/photos/` with the dish written on it. It must not overwrite a real log: refuse if
`data/waste_log.csv` exists unless run with `--force`, and write to `data/` only.

## Task 2: dashboard (`streamlit run dashboard.py`)

Read the files fresh on each rerun and offer an auto-refresh (every 5 s, on/off) so a new throw
shows up live during the demo video. A date picker (default today; if today has no rows, the
latest day with rows). Pages (sidebar or tabs):

1. **Today**: total kg wasted, total cost (UZS, thousands separated by spaces: `1 250 000 so‘m`),
   number of throws; a bar chart of kg per dish, largest first; the last 10 throws as a table
   with a small photo thumbnail. A chart of kg wasted per day over all days.
2. **Portions**: a form to enter portions cooked today per dish (saves to `cooked.csv`). Then a
   table per dish: cooked, wasted kg, wasted portions = wasted g / grams_per_portion, eaten =
   cooked − wasted portions, **suggested next time = ceil(eaten × 1.05)**, and the saving if they
   cook that (portions and UZS). Example to match: cooked 120, about 24 wasted, so 96 eaten,
   suggest 101. If cooked portions were entered for several days, base the suggestion on the
   average eaten over those days, and say how many days it used.
   Only dishes from dishes.json are planned; `plate waste`, `prep scraps`, `unsure` are shown as
   kg and cost only (cost at the average price_per_kg).
3. **Check throws** (for the accuracy numbers): one throw at a time: its photo, the AI's dish
   and reading; buttons "Correct" or pick the right dish / type the right reading; save to
   `review.csv`; a "next unchecked" button.
4. **Accuracy**: over reviewed throws, % where `ai_dish == true_dish` and % where `ai_reading_g`
   is within ±2 % (or ±5 g) of `true_reading_g`; a confusion table (true dish × AI dish). Show
   n, and say "not enough checked yet" below 10.
5. **Menu**: dishes.json as an editable table (name, grams per portion, price per kg); Save.

Handle: no log file yet (friendly message, a hint to run the capture script or make sample data);
missing photo; empty `ai_reading_g`; a row whose dish is not in dishes.json.

Look: clean and readable on a laptop screen during a 2–3 minute video; big numbers on top. Text in
English (the jury reads English); dish names as they are in the data.

## Task 3: README.md and the public repo

The hackathon requires a public GitHub repo. README: what WasteLens does (one paragraph), the
waste problem it targets (leftover cooked food in catering kitchens; success = kg wasted per day,
before vs after), hardware (Orbbec Gemini 335L, used as an RGB camera; a digital scale; a bin),
how it works (the diagram above), setup (`py -3.13 -m pip install -r requirements.txt`; the
Microsoft Store Python can't open cameras on Windows), how to run both programs, accuracy (leave a
placeholder table to fill), limitations (mixed plate waste, liquids poured down the drain,
predictions need 2–4 weeks of data, Gemini's free tier lets Google use the photos), what's next.
Before the first commit, check that `gemini_key.txt` is ignored and no key is in any file.

## Rules

- Don't edit `wastelens_test.py` or `cam_check.py`, and never write to `waste_log.csv` or
  `photos/` (except sample data from Task 1). If you need a change in the capture side, write it
  down and ask.
- Python 3.13 on Windows; run with `py -3.13`. Keep dependencies few.
- No database, no login, no web server other than Streamlit.

## Done when

- `py -3.13 make_sample_data.py` then `py -3.13 -m streamlit run dashboard.py` shows all five pages
  with numbers.
- Entering cooked portions gives a suggestion that matches the 120 → 101 example.
- Checking 10 throws shows accuracy percentages.
- With auto-refresh on, a new row appended to the log shows within 5 s.
