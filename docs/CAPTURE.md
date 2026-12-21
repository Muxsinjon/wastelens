# Capture on Windows

Use python.org Python 3.13 with the Python launcher and PowerShell. Run these commands from the repository folder. On a machine with Windows Package Manager, install the interpreter with:

```powershell
winget install --exact --id Python.Python.3.13
```

Open a new PowerShell session after installation. The password prompt below accepts the Gemini key without echoing it or storing it in command history.

```powershell
py -3.13 -m pip install -r requirements.txt
py -3.13 -m unittest discover -s tests -v
$env:GEMINI_API_KEY = (Get-Credential -UserName Gemini -Message 'Enter the Gemini API key as the password').GetNetworkCredential().Password
$env:WASTELENS_DATASET = 'demo'
py -3.13 wastelens_test.py --list-cameras
py -3.13 wastelens_test.py --camera 1 --review-all
```

Index 1 was the GENERAL WEBCAM in the original 1280×720 test. Camera indices can change. With no explicit index capture searches for an Orbbec RGB camera. Close other camera apps if opening fails. Draw the food and display rectangles when prompted and press Enter after each. R redraws them. Calibration is stored per dataset with camera index and frame dimensions. Redraw after moving the camera or replacing a device at the same index.

For a physical service, set the same dataset in each PowerShell terminal. Use the dashboard version with dataset selection and choose Live / Real case. Launch the two programs in separate terminals.

```powershell
$env:WASTELENS_DATASET = 'live'
py -3.13 wastelens_test.py --camera 1 --auto --settle 2.5 --motion 6
```

```powershell
$env:WASTELENS_DATASET = 'live'
py -3.13 -m streamlit run dashboard.py
```

## Operating the scale

1. **Baseline.** Start with a settled empty bin and press SPACE. The first request reads only the LCD. Check the displayed baseline. It produces no waste record.
2. **Ready.** Add one item, remove hands, and wait for a steady display. In manual mode press SPACE. Automatic mode waits for motion to settle and a changed food region. SPACE still works for small or missed changes. Increase --settle for a bouncing scale. Lower --motion for smaller changes if lighting is stable.
3. **Analyzing.** Wait before adding anything else. The live preview continues. The worker uses a frozen snapshot. A persistent change in the food or display region triggers one automatic check after settling. If the scene changes again during that check, follow the on-screen SPACE prompt once the scale settles.
4. **Review required.** Inspect the frozen image inset, visual description, AI values, and proposed correction. C cycles categories. W starts entry of the cumulative scale reading in whole grams. Backspace edits and Enter confirms. Use --review-all to check even confident event predictions. The CSV retains the original AI fields and marks staff-confirmed events as staff.
5. **Reconcile.** Wait for a clear, settled scene and press SPACE. Check all outstanding weight since the last confirmed event. If different additions cannot be distinguished, explicitly confirm mixed waste. If the reading has fallen, correct it with W or deliberately start a new baseline. Readings within ±2 g of the last confirmed baseline add no event and return to Ready. The baseline stays fixed so small additions can accumulate. Use --weight-tolerance GRAMS to adjust this threshold.
6. **Error or skip.** T retries the original frozen snapshot after an API error, or retries the file save after a storage error. S abandons that snapshot and keeps the prior baseline. With a confirmed baseline, the next delta needs operator reconciliation. B followed by Y explicitly discards the outstanding delta and requires a fresh baseline. N cancels the reset. Q or Esc exits.

The default model is gemini-3.5-flash-lite. --model or GEMINI_MODEL overrides it. --dishes accepts comma-separated menu names. --scale-unit g uses the original whole-gram SF-400 display convention. In that mode a spurious decimal segment is ignored. Use --scale-unit kg for a decimal kilogram display. Reported unit conflicts require review. The operator entry range is 0–10,000 g. --scale-only writes display crops and scale_test.csv inside the selected dataset.

## Files, faults and recovery

Live is the default. Demo and live each have waste_log.csv, photos/, cooked.csv, review.csv and an optional menu.json under their own data directory. Root dishes.json supplies the default menu. Restart capture after changing the menu. Event time is the snapshot time in Tashkent. Capture publishes the CSV atomically under waste_log.csv.lock. An acknowledged event references a complete JPEG. A power loss between photo creation and CSV publication may leave an unreferenced JPEG.

- **Key, permission or model error.** Check the configured key, API access and model. Restart after changing environment variables. Keep API keys, runtime data and calibration private.
- **Timeout, quota or temporary service failure.** Each request has a 30-second SDK timeout and at most one automatic retry for transient failures. Wait for quota or connectivity to recover before T. Authentication errors have no automatic retry. After quitting, an in-flight worker can take the remaining request/retry time to exit.
- **Disk or lock error.** Free space and close programs holding the CSV open, then press T. The baseline advances after a successful write.
- **Camera loss or interrupted session.** Stop adding items. Record the last confirmed reading, compare the last saved CSV row/photo to the physical scale, and account for outstanding food before re-baselining. Pending snapshots exist in memory only. On a restart the operator establishes a fresh baseline.
- **Rollback.** Stop both programs. Back up the selected dataset and its photos to a restricted folder. For a temporary Phase 1 fallback, use a separate checkout of commit 0d53ab6 and copy a verified backup of the dataset there. Retain the original backup. Phase 1 has different reset and reconciliation behavior. Avoid running two capture processes against the same bin.

## Migrate verified physical events

Stop legacy capture, back up the legacy folder and destination, then inspect the original photos and independent measurement notes. A row number, dish label or 115 g reading alone does not establish provenance. The utility checks a matching .sample-log.sha256 prefix when available. Without a matching marker, operator verification is the provenance check. Only select IDs with independent evidence. Reviews and cooked counts require separate verification.

From the new checkout in PowerShell:

```powershell
$legacy = Read-Host 'Full path to the legacy data directory'
$id = Read-Host 'Event ID independently verified against photo and measurement notes'
py -3.13 migrate_capture.py --source "$legacy" --destination ".\data\live" --verified-id "$id"
```

Check the dry-run result. To import that selection:

```powershell
py -3.13 migrate_capture.py --source "$legacy" --destination ".\data\live" --verified-id "$id" --apply
```

Repeat --verified-id for additional verified events in the same command. Missing photos, duplicate IDs, conflicting destination photos, invalid schema and unsafe paths stop the import. Re-running a completed selection reports a collision. The original source files remain available for audit.

## Physical release checklist

- Establish a 0 g baseline. Compare a single independently weighed item with the scale, its CSV delta, the saved photo and the dashboard.
- Bring the cumulative reading from 115 to 200 g. Expect an 85 g second event. Trigger again at 200 g and confirm the row count holds.
- Move existing food and pass a hand over the bin. Check settling behavior, duplicate suppression and preview responsiveness. Verify mixed waste and correct an unreadable display in review.
- Empty the scale. Verify the baseline stays at its last confirmed value until B/Y and a fresh baseline.
- Add food during analysis. Inspect the first frozen image, then verify the automatic follow-up accounts for the remaining delta before another deposit. Check event order and photos.
- Disconnect the network during a request. Verify preview movement, bounded failure, baseline retention and T recovery. Check an invalid key and a disconnected camera.
- Enable Overview auto-refresh. Check live and demo separately and confirm a physical event appears only in the selected dataset.

The original carrot trial predates these changes. Physical accuracy, lighting sensitivity, stability thresholds and Windows device behavior need verification on the actual equipment. Model confidence is self-reported. Use reviewed throws to measure accuracy. Small or obscured deposits may escape motion detection, and the system cannot recover separate food identities from a single combined reading.
