# WasteLens: Arbiter Hacks V1, Theme Track "Rethinking Waste"

## The problem

Catering kitchens in Uzbekistan (school, university and factory canteens, wedding and event caterers) cook
plov, shurpa, lagman, manti and salads in large batches every day. What isn't eaten is thrown away. Staff
know food is wasted, but not **which dish**, **how much** or **what it cost**, so the next day's quantities are
set by habit and the same dishes are overcooked again.

That waste matters three ways:

- **Economic:** every portion in the bin was paid for in ingredients, gas and labour. A kitchen that doesn't
  measure it can't see which dish is losing money.
- **Environmental:** food sent to landfill wastes the water, land and energy used to grow and cook it, and
  rotting food releases methane.
- **Social:** food that is never cooked in excess doesn't need to be thrown away; cooking closer to real demand
  is the simplest form of prevention.

**How we measure success:** kilograms of cooked food wasted per day, per dish, before and after the kitchen
follows WasteLens's suggestions.

## What WasteLens does

A camera looks down at the kitchen's waste bin, which stands on an ordinary digital scale. When food is thrown
away, WasteLens compares the bin before and after, identifies **which dish** was added and reads **how many
grams** from the scale's own display. The dashboard then answers four questions within seconds:

1. How much food was wasted today?
2. What did it cost?
3. Which dishes were responsible?
4. What should we cook differently next time?

The suggestion is transparent arithmetic, not a prediction model: if 120 portions of plov were cooked and 24
portions' worth came back, about 96 were eaten, so cook about 101 next time (96 + 5 %, rounded up).

## How we built it

- **Capture.** Python and OpenCV on a Windows laptop. Tested with an Orbbec Gemini 335L (as an RGB camera) and
  a general 1280×720 webcam.
- **Scale without wiring.** Instead of a load cell, the camera reads the display of the scale the kitchen
  already owns. Weight of a throw = new reading − previous reading. Seven-segment digits are easy to misread
  (a 6 for an 8, a smudge for a decimal point), so the prompt describes the display's format and the program
  keeps only the digits for a grams-only scale.
- **Recognition.** Google Gemini (`gemini-3.5-flash-lite`) receives the before photo, the after photo, a crop of
  the display and the menu, and answers in JSON: dish, confidence, digits. When it is unsure, staff choose from
  the menu, so a wrong guess doesn't enter the data silently.
- **Hands-free mode.** Capture triggers itself when movement in the bin stops for 2.5 seconds.
- **Data you can trust.** Physical measurements (`data/live/`) and synthetic demo data (`data/demo/`) are kept
  in separate folders, labelled on every page, and never combined. The capture program appends events under a
  file lock; the dashboard only reads them.
- **Dashboard.** Streamlit. It opens on a short story page (the ideal case: world food-waste
  figures from the UNEP Food Waste Index Report 2024, how it works, and a day's waste printed as a receipt), then
  six working pages: Today, Cook less, Trends, Check throws, Accuracy and Menu. The demo menu uses well-known
  international dishes with example USD costs. Costs
  come from the kitchen's own menu (cost per kg); anything not on the menu is costed at the average and marked
  as an estimate.
- **Honest accuracy.** Accuracy is computed only from events a person has checked against the photo, with the
  scale counted correct within 5 g or 2 %. Gemini's self-reported confidence is shown but never treated as
  accuracy.
- **Tests.** 31 automated tests on synthetic data cover the calculations, every dashboard page, missing and
  corrupt photos, and the separation of the two datasets.

## What we measured

The prototype works end to end on real hardware. In our physical trial, a whole raw carrot weighing **115 g**
was placed in the bin on an SF-400 scale under a 1280×720 webcam. Gemini read **115 g**, classified it as
"prep scraps" (reported confidence 0.95) and answered in **6.5 seconds**; the event appeared in the dashboard.
An earlier trial with the Orbbec camera logged 277 g of cooked rice as rice, matching the scale.

These are single trials, not accuracy statistics. The Review and Accuracy pages exist so that a kitchen trial
produces real figures: dish accuracy, scale accuracy and mean reading error over every reviewed event.

The screenshots in this repository use synthetic demo data and are labelled as such.

## Where this goes next

The prototype is built and works. What we have **not** yet done is the field deployment that would measure
impact:

1. **A 2–4 week trial in one canteen:** record a baseline week, then follow the suggestions and compare kg
   wasted per day.
2. **A daily report to the chef** (for example on Telegram) with yesterday's costliest waste and tomorrow's
   suggested portions.
3. **A load cell option** for kitchens whose scale display the camera can't read.
4. **An offline model** trained on reviewed photos, so no photo leaves the kitchen.

## Limitations

- Mixed plate waste can't be split into dishes; it is logged as "plate waste (mixed)".
- Liquids poured down the drain are never weighed.
- Suggestions need several recorded service days, and cooked portions entered for them.
- Menu costs are estimates until the kitchen enters its own.
- On Gemini's free tier, Google may use the photos to improve its products; a kitchen must agree to this or use
  a paid tier. Photos are taken only with the kitchen's permission and kept private.
