# WasteLens capture

## Windows setup

Install Python 3.13 from python.org. Open PowerShell in the repository folder. The credential prompt accepts the Gemini key without echoing it or putting its value in command history.

```powershell
py -3.13 -m pip install -r requirements.txt
$env:GEMINI_API_KEY = (Get-Credential -UserName Gemini -Message 'Enter your Gemini API key as the password').GetNetworkCredential().Password
$env:WASTELENS_DATASET = 'live'
py -3.13 wastelens_test.py --list-cameras
py -3.13 wastelens_test.py --camera 1
```

Camera 1 was the GENERAL WEBCAM in the reported 1280×720 SF-400 test. Check the listed index on each machine. With no explicit index the program searches for the Orbbec RGB camera. The default model is gemini-3.5-flash-lite.

## Manual and automatic capture

Press R to draw the food and scale-display rectangles, then Enter after each rectangle. Calibration saves in the selected dataset. Capture initially uses the existing root calibration when the dataset has none. Press SPACE with the bin settled to establish the baseline. Add food, let the scale settle, then press SPACE again. Wait for Saved before adding another item. On Error, keep the bin steady and press SPACE to retry. The last confirmed reading remains available. If prompted, choose the dish or type the scale reading in the terminal. Press B after emptying the bin, then SPACE for a new baseline. Q or Esc closes the preview.

To enable the existing motion trigger, run:

```powershell
py -3.13 wastelens_test.py --camera 1 --auto
```

Motion in the food rectangle followed by 2.5 seconds of stillness triggers capture. SPACE still works. Manual staff input pauses the preview. Motion and triggers during analysis are ignored. Quitting during analysis discards that pending result and the process may wait for the API call to finish.

## Dataset and privacy

Live is the default. For a rehearsal, select demo in the same PowerShell session before launch:

```powershell
$env:WASTELENS_DATASET = 'demo'
py -3.13 wastelens_test.py --camera 1
```

Only live and demo are valid. Each uses its own data/live/ or data/demo/ directory for waste_log.csv, photos/, cooked.csv, review.csv and optional menu.json. Capture creates the photos directory and writes the event log on the first positive deposit. The dashboard owns cooked portions and reviews. The default menu comes from root dishes.json. Configure both programs for the same dataset. --scale-only writes a separate scale_test.csv and display crops within that dataset.

The legacy data/waste_log.csv may contain synthetic and real events. Preserve it and its photos. Migrate verified physical records separately after checking their provenance. Each event publishes a complete CSV snapshot under waste_log.csv.lock. This copies the log once per positive deposit and suits the hackathon dataset size.

## Physical acceptance check

1. Choose the test dataset and record its initial row count. Place the SF-400 and empty bin in view, zero the scale, confirm both rectangles, then press SPACE for a 0 g baseline.
2. Add an independently weighed 115 g item. Press SPACE several times during analysis. Verify that the preview keeps moving and exactly one new row records 115 g with a matching JPEG.
3. Bring the scale to 200 g and trigger again. Expect an 85 g event. Trigger at 200 g again and verify the row count stays unchanged.
4. Open the dashboard version that supports dataset selection and check both events in the same dataset. Check the other dataset retains its prior row count. Repeat a settled deposit with --auto.
5. For a hardware-free regression check, run `py -3.13 -m unittest discover -s tests -v`. The tests use temporary folders and mocked Gemini responses.

Scale accuracy still depends on framing, contrast and settled weight. Multiple deposits during analysis can combine in the next measured delta.
