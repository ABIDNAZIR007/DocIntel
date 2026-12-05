# Walkthrough script

1. Start the app with `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`; open the dashboard.
2. Upload `digital_4.pdf`, `digital_1.pdf`, `matching_copy.xlsx`, `ocr_7.png`, and `broken.pdf` from the labeled dataset. Observe queued / processing / completed / failed states.
3. Select digital_4.pdf: inspect its total mismatch, source text, JSON and validation. Explain that a completed document can need human review.
4. Correct total to subtotal + tax after checking source context, enter a reason, save and inspect version and history.
5. Search `advisory` in semantic mode (synonym expansion matches Consulting). Search `INV-0001` in keyword mode.
6. Compare record IDs of digital_1.pdf and matching_copy.xlsx. Expect all fields to match, with duplicate invoice flags on both records.
7. Select broken.pdf; show failed state and retry. The corrupt input remains corrupt, so the retried job should fail again with updated attempt count.
8. Open API documentation and show tests plus the measured report.

The browser smoke-test script is `scripts/demo.py`. It uses real React and FastAPI with a local in-process transport bridge because direct Chromium navigation was blocked by the development environment. See `evaluation/browser_test.txt` for the actual outcome.

`walkthrough.mp4` is a captioned video assembled from actual Chromium screenshots at each successful smoke-test step (not continuous screen recording). Recreate it with `python scripts/make_walkthrough.py` after running the demo script; FFmpeg is required.
