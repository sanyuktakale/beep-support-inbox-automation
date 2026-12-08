# Submission & Reproduction Guide – Beep Support Inbox Automation

## 1. Prerequisites & Installation (macOS)

1. Ensure Python 3.11+ is installed (`python3.11 --version`).
2. From the project root (`beep-support-inbox-automation`), create and activate a virtual environment, then install dependencies:
   ```bash
   python3.11 -m venv .venv
   source .venv/bin/activate
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```
   (`requirements.txt` installs `pandas`, `openpyxl`, `python-dotenv`, and `pytest`.)

## 2. Environment Variable Configuration

1. Copy the template environment file without committing any secrets:
   ```bash
   cp .env.example .env
   ```
2. Optional variables in `.env`:
   - `GEMINI_API_KEY`: Optional Gemini API key used only if an ambiguous message misses deterministic rules (never commit `.env` to GitHub).
   - `GEMINI_MODEL`: Defaults to `gemini-3.5-flash-lite`.
   - `ENABLE_AI_FALLBACK`: `true` (default) or `false`.
   - `GEMINI_TIMEOUT_SECONDS`: Defaults to `15.0`.
   - `USD_TO_INR_RATE`: Defaults to `93.0431` (overridable without editing code).
   - `LOG_LEVEL`: Defaults to `INFO`.

## 3. Executing the Complete Workflow

Run all phases (1 → 5) in strict sequential order with one command:

```bash
.venv/bin/python -m src.main --full
```

Or run individual stages step-by-step:

```bash
# Phase 3: Classify all 200 messages -> data/output/classifications.csv
.venv/bin/python -m src.main

# Phase 4: Draft & policy-validate 10 selected replies -> data/output/draft_replies_10.csv
.venv/bin/python -m src.replies.reply_generator

# Phase 5: Export Excel, CSVs, cost reports & summary -> data/output/*
.venv/bin/python -m src.export.exporter

# Reproducible 40-example internal evaluation -> data/output/evaluation/*
.venv/bin/python -m src.evaluation.metrics
```

## 4. Generating Only the Official 3-Column Submission CSV

To generate and strictly validate `data/output/beep_submission.csv` (`message_id,intent,draft_reply`, 200 rows, 10 populated replies, 190 blank replies) directly from the existing Phase 3 and Phase 4 outputs:

```bash
.venv/bin/python -m src.export.exporter --beep-only
```

## 5. Running the Test Suite

Run the full automated suite (uses deterministic tests and mocked Gemini responses; requires no API key):

```bash
.venv/bin/python -m pytest tests/ -v
```

*(Optional, incurs API usage if a key is provided)*:
```bash
RUN_LIVE_GEMINI_SMOKE=1 GEMINI_API_KEY="your-key" .venv/bin/python -m pytest tests/test_pipeline.py -k live -v
```

## 6. Importing the Final CSV into Google Sheets

1. Open [Google Sheets](https://sheets.google.com) and create a **Blank spreadsheet**.
2. Click **File → Import → Upload**.
3. Select `data/output/beep_submission.csv`.
4. Choose:
   - **Import location**: Replace spreadsheet
   - **Separator type**: Detect automatically
   - **Convert text to numbers, dates, and formulas**: **No** (recommended to keep `message_id` and quoted text exact)
5. Click **Import data**.
6. Verify the sheet shows **3 columns** (`message_id`, `intent`, `draft_reply`) and **201 rows** (1 header + 200 messages, with 10 populated `draft_reply` cells and 190 blank cells).

*(Optional multi-tab workbook)*: Upload `data/output/support_results.xlsx` to Google Drive, right-click it, and select **Open with → Google Sheets** to view all 4 formatted tabs (`Support Inbox`, `Intent Summary`, `Reply Review`, `API Cost Report`).

## 7. Sharing the Google Sheet

1. Click the **Share** button in the top-right corner of the imported Google Sheet.
2. Under **General access**, change **Restricted** to **Anyone with the link**.
3. Keep the role set to **Viewer** (so evaluators can inspect and copy without accidental edits).
4. Click **Copy link** and include that URL in your Beep submission form.

## 8. Reproducing All Results Cleanly

To reproduce every output file and metric from a clean checkout:

```bash
.venv/bin/python -m src.main --full
.venv/bin/python -m src.evaluation.metrics
.venv/bin/python -m pytest tests/ -v
```

This regenerates:
- `data/output/classifications.csv` (200 rows)
- `data/output/draft_replies_10.csv` (10 policy-approved rows)
- `data/output/beep_submission.csv` (official 3-column CSV)
- `data/output/support_results.xlsx` & `data/output/support_results.csv`
- `data/output/cost_report.csv`, `data/output/cost_scenarios.csv`, `data/output/cost_analysis.md`, `data/output/phase5_summary.txt`
- `data/output/evaluation/{evaluation_dataset.csv,evaluation_metrics.json,confusion_matrix.csv,evaluation_report.md}`
