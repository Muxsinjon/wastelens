# WasteLens: write-up draft (Arbiter Hacks V1, Theme Track: Rethinking Waste)

Draft. Fill the [brackets] after testing; keep claims to what we measured.

## The waste problem

Catering kitchens (canteens, school and factory kitchens, wedding and event caterers in Uzbekistan)
cook large batches of plov, shurpa, lagman and other dishes every day, and much of what isn't eaten is
thrown away. The kitchen usually knows that food is wasted, but not **which dish** and **how much**, so
tomorrow's quantities are a guess and the same dishes are overcooked again and again.

**How we measure success:** kilograms of cooked food wasted per day, per dish, before and after the
kitchen follows WasteLens's portion suggestions.

## What it does

A camera looks at the kitchen's waste bin, which stands on an ordinary digital scale. Each time food is
thrown away, WasteLens compares the bin before and after, recognises **which dish** was added, and
reads **how many grams** it weighed from the scale's own display. A dashboard shows waste per dish in
kilograms and in money, and suggests how many portions to cook next time: if 120 portions were cooked
and about 24 came back, about 96 were eaten, so cook about 101 (96 + 5 %).

## How we built it

- **Camera:** an Orbbec Gemini 335L, used as a 1280×800 colour camera over the bin.
- **Scale:** any digital scale with a visible display. Instead of wiring a load cell, the camera reads
  the display, so any kitchen can use the scale it already has. Weight of a throw = new reading −
  previous reading.
- **Recognition:** Google Gemini (gemini-3.5-flash-lite, about 2 s per throw) gets the before photo,
  the after photo and a zoomed crop of the display, plus today's menu, and answers in JSON: the dish,
  its confidence and the digits it sees. If it is unsure, staff pick the dish from a list, so a wrong
  guess never goes into the data silently.
- **Reading the display reliably:** seven-segment digits fool image models (a 6 looks like an 8, a
  smudge looks like a decimal point), so the script tells Gemini the display's format and keeps only
  the digits for a grams-only scale (62.1 → 621).
- **Hands-free mode:** the script captures by itself when motion in the bin stops and the scale has
  settled.
- **Data:** one CSV row per throw (dish, grams, Gemini's own guess, confidence, who decided), read by a
  Streamlit dashboard that also records cooked portions and lets a person check throws to measure
  accuracy.

## Accuracy (measured)

| What | Result | Tested on |
| --- | --- | --- |
| Scale display read correctly | [x / n] | [n] readings, kitchen scale, whole grams |
| Dish recognised correctly | [x / n] | [n] throws, [which foods] |
| Time per throw | about [2] s | gemini-3.5-flash-lite |

## Limitations

- Mixed plate waste can't be split into dishes; it is logged as "plate waste (mixed)".
- Liquids poured down the drain (soup broth) are never weighed.
- Portion predictions need 2–4 weeks of data before they are trustworthy.
- On Gemini's free tier, Google may use the photos to improve its products; a kitchen must agree to this,
  or use the paid tier.
- A deep bin hides the food at the bottom; a wide, shallow container works best.

## What's next

1. A daily Telegram report to the chef.
2. A load cell instead of reading the display, for kitchens whose scales have no readable display.
3. Our own offline model trained on the collected photos, running on a laptop GPU, so no photo leaves
   the kitchen.
4. A trial in one real kitchen for 2–4 weeks to measure kg wasted per day before and after.
