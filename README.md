# WasteLens

WasteLens helps catering kitchens see which cooked dishes come back as waste, what that food cost, and how many portions to prepare next time. The measure of success is kilograms wasted per day before and after the kitchen acts on a recommendation. This prototype was built for Arbiter Hacks V1, Rethinking Waste.

## How it works

An Orbbec Gemini 335L serves as an RGB camera above a waste bin on a digital scale. The capture program compares before and after images, asks Gemini to identify the dish and read the scale, and lets staff correct uncertain results. Each throw's weight is the change in scale reading.

```text
Camera + scale → wastelens_test.py → data/waste_log.csv + data/photos/
                                              ↓
                            dishes.json → dashboard.py
                                              ↓
                                 data/cooked.csv + data/review.csv
```

## Run on Windows

Use Python 3.13 from python.org. The Microsoft Store build can prevent the capture program from opening cameras. From the repository folder run:

```powershell
py -3.13 -m pip install -r requirements.txt
```

For a camera-free demo, use a separate checkout and generate fictional measurements once. The generator creates 75 throws and labeled placeholder photos. It refuses an existing log by default. Use `--force` only in an idle demo checkout to regenerate a log verified as sample data.

```powershell
py -3.13 make_sample_data.py
py -3.13 -m streamlit run dashboard.py
```

For real measurements, use a checkout without sample data. Connect the camera, position the scale display in view and configure Gemini for the capture program locally. Start capture and follow the camera window prompts. Run the Streamlit command above in a second terminal. The dashboard itself needs no camera or API key.

```powershell
py -3.13 wastelens_test.py --list-cameras
py -3.13 wastelens_test.py
```

## Use the dashboard

- **Today** shows waste, estimated cost, recent photos and the trend across service days. Enable five-second refresh during a live service.
- **Portions** records cooked portions for the selected date. Leave unknown counts blank. Suggested preparation is average eaten portions across recorded cooking days through that date, plus 5%, rounded up. For 120 cooked and 24 wasted, 96 were eaten and 101 are suggested. Non-menu waste uses the average menu price for cost estimates.
- **Check throws** lets staff accept both AI values or enter a verified dish and scale reading. Saving another review for the same throw replaces its previous review.
- **Accuracy** compares the original AI values to all human reviews. The scale passes within 2% or 5 g, whichever is larger.
- **Menu** edits dish names, portion weights and prices. Keep dish names consistent with past records. Prices and portion weights start as estimates.

## Accuracy on real measurements

Fill this table after checking kitchen measurements. Sample throws are for demonstrations only.

| Reviewed throws | Dish accuracy | Scale accuracy |
| --- | --- | --- |
| Pending | Pending | Pending |

## Limitations and next steps

Mixed plate waste can be hard to assign to a single dish. Liquids poured down the drain bypass the scale. Use 2–4 weeks of kitchen data before relying on preparation predictions. Gemini's free tier allows Google to use submitted photos. Obtain kitchen permission before capture and keep photos, operational records and API keys private.

Next, validate the scale readings and dish labels against staff checks, replace estimated menu costs with kitchen figures, and compare daily waste before and after changing preparation.
