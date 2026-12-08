# Pehla Kadam – AI-Powered Support Inbox Automation

Deterministic-first bilingual (English/Hinglish) customer support triage, policy-controlled reply drafting, API cost analysis, and Google Sheets–ready export pipeline for **Pehla Kadam** (a fictional ed-tech company created for the Beep Gen AI Tools & Automation assignment).

---

## Table of Contents

- [Problem Statement](#problem-statement)
- [Business Objective](#business-objective)
- [Key Features](#key-features)
- [Architecture Diagram](#architecture-diagram)
- [Technology Stack](#technology-stack)
- [Project Folder Structure](#project-folder-structure)
- [Installation Instructions (macOS)](#installation-instructions-macos)
- [Environment Configuration](#environment-configuration)
- [Execution & Test Commands](#execution--test-commands)
- [Output File Descriptions](#output-file-descriptions)
- [Google Sheets Import Instructions](#google-sheets-import-instructions)
- [Methodologies](#methodologies)
- [Known Limitations](#known-limitations)
- [What Broke During Development](#what-broke-during-development)
- [Approaches Discarded and Why](#approaches-discarded-and-why)
- [Future Improvements](#future-improvements)

---

## Problem Statement

Ed-tech support teams receive high volumes of repetitive, mixed-language (English and Romanized Hindi/Hinglish) inquiries covering failed payments, refund requests, missing certificates, login/OTP failures, course access issues, pricing/discounts, job-guarantee questions, and opt-out (`STOP`) requests. Manual triage is slow and risks policy violations such as unauthorized job/internship promises, instant refund commitments, or incorrect pricing/EMI claims.

## Business Objective

1. **Reliable Triage**: Classify all 200 support messages from `data/input/support_messages_200.csv` into exactly eight approved intents while preserving original message IDs and ordering.
2. **Zero Policy Violations**: Generate exactly 10 draft replies aligned with `policies/reply_policy.txt`, under 60 words, polite, emoji-free, and matched to the customer's language (English or Hinglish).
3. **Transparent Cost & Auditability**: Separate actual API charges from hypothetical scenario projections, export Google Sheets–compatible CSV and formatted Excel deliverables, and document evaluation results honestly without fabricating ground-truth accuracy.

## Key Features

- **Hybrid Deterministic-First Classifier**: Resolves clear bilingual patterns locally with precedence-ordered rules (`src/classification/rules.py`) and routes only unresolved/ambiguous messages to optional Gemini AI fallback (`src/classification/ai_classifier.py`).
- **Strict Label & Human-Review Guardrails**: Enforces exact membership in the 8 approved intents (`validate_intent`) and sets `needs_human_review=True` whenever Gemini is unavailable or errors.
- **Policy-Controlled Reply Engine**: Parses rules directly from `policies/reply_policy.txt` (`load_reply_policy`), drafts 10 replies (`src/replies/reply_generator.py`), and enforces automated checks (`validate_reply`, `validate_reply_batch`).
- **Reproducible Cost Calculator**: Tracks Gemini `usageMetadata`, deduplicates retries by `request_id`, prevents coercing missing metadata to `0`, and models `1%`, `5%`, `10%`, and `100%` fallback scenarios per 1,000 messages (`src/export/cost_calculator.py`).
- **Submission-Grade Exports**: Produces the strict 3-column `data/output/beep_submission.csv`, 4-sheet formatted `data/output/support_results.xlsx`, 6-column `data/output/support_results.csv`, and evaluation/QA reports.

---

## Architecture Diagram

```mermaid
flowchart TD
    A["data/input/support_messages_200.csv<br/>(200 messages, read-only)"] --> B["Phase 1-2: Config & CSV Validation<br/>settings.py + csv_reader.py"]
    B --> C["Phase 3: Text Normalization & Rules<br/>rules.py (precedence-ordered)"]
    C --> D{"Rule Match?"}
    D -- "Yes (200/200 in assignment run)" --> E["validate_intent()<br/>(8 official intents)"]
    D -- "No (Ambiguous / Typos)" --> F{"GEMINI_API_KEY Set?"}
    F -- "Yes" --> G["Gemini Fallback<br/>ai_classifier.py"]
    G --> H{"Valid Official Intent?"}
    H -- "Yes" --> E
    H -- "No / API Error" --> I["Fallback Intent +<br/>needs_human_review = True"]
    F -- "No" --> I
    I --> E
    E --> J["data/output/classifications.csv<br/>(message_id, intent)"]
    J --> K["Phase 4: Reply Generator (10 IDs)<br/>reply_generator.py"]
    P["policies/reply_policy.txt"] --> K
    K --> L["Policy Validator Gate<br/>policy_validator.py"]
    L --> M["data/output/draft_replies_10.csv"]
    M --> N["Phase 5: Export & Cost Calculator<br/>exporter.py + cost_calculator.py"]
    J --> N
    A --> N
    Q["src/config/gemini_pricing.json"] --> N
    N --> O["Deliverables in data/output/<br/>beep_submission.csv, support_results.xlsx,<br/>support_results.csv, cost_report.csv,<br/>cost_scenarios.csv, cost_analysis.md"]
```

For full component details, see [docs/architecture.md](docs/architecture.md).

---

## Technology Stack

| Layer | Technology | Purpose |
|---|---|---|
| Language | Python 3.11+ | Core application and type-annotated modules |
| Data & Export | `pandas`, `openpyxl` | DataFrame joins, UTF-8 CSVs, formatted 4-sheet Excel workbook |
| Configuration | `python-dotenv`, `json`, `os` | Environment config and externalized `gemini_pricing.json` |
| Optional AI Client | Python stdlib `urllib.request` | Gemini `generateContent` REST calls with header-based API key |
| Testing | `pytest` | Deterministic unit, integration, policy, and regression suite |

---

## Project Folder Structure

```text
beep-support-inbox-automation/
├── .env.example
├── .gitignore
├── README.md
├── requirements.txt
├── data/
│   ├── input/
│   │   ├── reply_policy.txt
│   │   └── support_messages_200.csv        # Original 200-message dataset (unmodified)
│   └── output/
│       ├── beep_submission.csv             # Official 3-column submission CSV (200 rows)
│       ├── classifications.csv             # Phase 3 intents (200 rows)
│       ├── draft_replies_10.csv            # Phase 4 selected replies (10 rows)
│       ├── final_submission.csv            # Alias 3-column validated CSV
│       ├── support_results.xlsx            # 4-sheet formatted Excel workbook
│       ├── support_results.csv             # 6-column full inbox audit CSV
│       ├── cost_report.csv                 # Actual usage / tier cost table
│       ├── cost_scenarios.csv              # Actual vs. 1%, 5%, 10%, 100% scenarios
│       ├── cost_analysis.md                # Detailed API cost report
│       ├── phase5_summary.txt              # Export summary & Sheets instructions
│       ├── phase6_qa_report.txt            # End-to-end QA report
│       └── evaluation/
│           ├── evaluation_dataset.csv      # 40-example internal benchmark (ground truth)
│           ├── evaluation_metrics.json     # Accuracy, P/R/F1, difficulty breakdown
│           ├── confusion_matrix.csv        # 8x8 confusion matrix
│           └── evaluation_report.md        # Markdown evaluation report
├── docs/
│   ├── architecture.md
│   ├── cost_analysis.md
│   ├── quality_assurance.md
│   └── submission_guide.md
├── policies/
│   └── reply_policy.txt
├── prompts/
│   ├── classification_prompt.txt
│   └── reply_prompt.txt
├── src/
│   ├── main.py                             # Phase 3 CLI & --full end-to-end pipeline
│   ├── config/
│   │   ├── settings.py
│   │   └── gemini_pricing.json
│   ├── processing/
│   │   └── csv_reader.py
│   ├── classification/
│   │   ├── rules.py
│   │   ├── ai_classifier.py
│   │   └── classifier.py
│   ├── replies/
│   │   ├── reply_generator.py
│   │   └── policy_validator.py
│   ├── export/
│   │   ├── cost_calculator.py
│   │   └── exporter.py
│   └── evaluation/
│       └── metrics.py
└── tests/
    ├── test_beep_submission.py
    ├── test_classifier.py
    ├── test_cost_calculator.py
    ├── test_evaluation.py
    ├── test_exporter.py
    ├── test_pipeline.py
    ├── test_policy.py
    └── test_replies.py
```

---

## Installation Instructions (macOS)

```bash
cd beep-support-inbox-automation
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## Environment Configuration

1. Create a local `.env` from the template (never commit `.env` to GitHub):
   ```bash
   cp .env.example .env
   ```
2. Configure optional variables:
   - `GEMINI_API_KEY`: Optional Gemini API key (only used if a message fails to match deterministic rules; normal tests and the 200-message run require no API key).
   - `GEMINI_MODEL`: Defaults to `gemini-3.5-flash-lite`.
   - `ENABLE_AI_FALLBACK`: `true` (default) or `false`.
   - `USD_TO_INR_RATE`: Optional override for INR conversion (defaults to `93.0431` from `src/config/gemini_pricing.json`).

---

## Execution & Test Commands

### Complete End-to-End Pipeline
```bash
.venv/bin/python -m src.main --full
```

### Individual Stage Commands
```bash
# Phase 3: Classify all 200 messages -> data/output/classifications.csv
.venv/bin/python -m src.main

# Phase 4: Generate & policy-validate 10 replies -> data/output/draft_replies_10.csv
.venv/bin/python -m src.replies.reply_generator

# Phase 5: Generate all exports & cost reports -> data/output/*
.venv/bin/python -m src.export.exporter

# Generate ONLY the official 3-column Beep submission CSV -> data/output/beep_submission.csv
.venv/bin/python -m src.export.exporter --beep-only

# Generate cost scenario reports -> data/output/cost_scenarios.csv & cost_analysis.md
.venv/bin/python -m src.export.cost_calculator

# Run reproducible 40-example internal evaluation -> data/output/evaluation/*
.venv/bin/python -m src.evaluation.metrics
```

### Test Execution Commands
```bash
# Run full automated test suite (mocked Gemini responses; no live API calls)
.venv/bin/python -m pytest tests/ -v
```
Verified latest test run: **115 passed, 1 skipped, 0 failed** in `0.69s` (the 1 skipped test is `test_optional_live_gemini_smoke`, which only runs when `RUN_LIVE_GEMINI_SMOKE=1` and `GEMINI_API_KEY` are explicitly set).

---

## Output File Descriptions

| File | Rows / Schema | Description |
|---|---|---|
| `data/output/beep_submission.csv` | 200 rows; `message_id, intent, draft_reply` | **Official 3-column Beep submission CSV** (10 selected replies populated, 190 blank) |
| `data/output/support_results.xlsx` | 4 formatted sheets | `Support Inbox` (200 rows), `Intent Summary` (8 intents), `Reply Review` (10 rows), `API Cost Report` |
| `data/output/support_results.csv` | 200 rows; 6 columns | Full inbox audit CSV (`message_id, received_at, message, intent, draft_reply, reply_status`) |
| `data/output/classifications.csv` | 200 rows; `message_id, intent` | Phase 3 deterministic classification output |
| `data/output/draft_replies_10.csv` | 10 rows; `message_id, intent, draft_reply` | Phase 4 policy-approved replies for the 10 selected IDs |
| `data/output/cost_report.csv` | 2 rows (`free_tier_actual`, `paid_tier_estimate`) | Actual API usage summary with `Unavailable` safeguard |
| `data/output/cost_scenarios.csv` | 5 rows (`actual_run` + `1%`, `5%`, `10%`, `100%`) | Reproducible per-1,000-message scenario table |
| `data/output/cost_analysis.md` | Markdown report | Actual `USD 0.00` report vs. hypothetical estimates and scope exclusions |
| `data/output/evaluation/*` | 4 artifacts | `evaluation_dataset.csv`, `evaluation_metrics.json`, `confusion_matrix.csv`, `evaluation_report.md` |
| `data/output/phase6_qa_report.txt` | Text report | End-to-end QA checklist and test breakdown |

---

## Google Sheets Import Instructions

1. Open [Google Sheets](https://sheets.google.com) and create a blank spreadsheet.
2. Select **File → Import → Upload** and choose `data/output/beep_submission.csv`.
3. Set **Import location** to *Replace spreadsheet*, **Separator type** to *Detect automatically*, and **Convert text to numbers, dates, and formulas** to **No**.
4. Click **Import data** and confirm 3 columns (`message_id`, `intent`, `draft_reply`) and 200 data rows (10 populated replies, 190 blank).
5. Click **Share → General access: Anyone with the link (Viewer)** to share with evaluators.

*(See [docs/submission_guide.md](docs/submission_guide.md) for optional Excel upload instructions.)*

---

## Methodologies

### Classification Methodology
- **Eight Approved Intents**: `payment_failed`, `refund_request`, `certificate_not_received`, `login_issue`, `course_access`, `price_question`, `job_guarantee_question`, `stop_messages`.
- **Deterministic-First + Precedence**: `rules.py` normalizes text without mutating stored messages and applies context-aware regex rules in precedence order (for example, resolving `"module 3 locked even after payment"` as `course_access`, `"after certificate will companies call me"` as `job_guarantee_question`, and `"UPI se pay kiya, amount deducted, access nahi mila"` as `payment_failed`).
- **Optional Gemini Fallback**: Only messages matching no deterministic rule route to `GeminiClassifier` (`prompts/classification_prompt.txt`, JSON mode). When Gemini is unavailable or errors, `HybridClassifier` sets `source="fallback"` and `needs_human_review=True`.

### Policy Validation Methodology
`src/replies/policy_validator.py` parses rules directly from `policies/reply_policy.txt` and rejects any reply violating:
- Maximum `59` words (`< 60` words), non-empty text, zero emojis, English/Hinglish language alignment.
- `payment_failed`: Mentions `5-7 working days` auto-reversal and requests `UPI transaction ID`; forbids instant refund promises.
- `refund_request`: States `7 days` / `< 30%` watched rule + `course switch` offer; forbids assuming eligibility without purchase date and watched percentage.
- `certificate_not_received`: States `24 hours` issuance and `48 hours` name-correction timelines.
- `job_guarantee_question`: Prohibits job/placement/internship guarantees while explaining skills, practice, and certificate.
- `price_question`: States `Rs 249` regular price, `Rs 1,499` Data Analytics Pro, no discount codes, and EMI unavailable.
- `stop_messages`: Single-line unsubscribe confirmation only.

### Actual API Cost & Hypothetical Cost Methodology
- **Actual Submitted Run**: Processed `200` messages with **0 Gemini API requests** (100% deterministic rule matches and deterministic policy templates). Actual Gemini API charges = **USD 0.00** (**INR 0.00**); token usage is **Not applicable / unavailable because no API calls were executed**; actual API cost per 1,000 messages = **USD 0.00**. API charges exclude infrastructure, development, and hosting costs.
- **Hypothetical Per-1,000-Message Estimates** (`gemini-3.5-flash-lite` paid-tier rates `$0.30`/1M input, `$2.50`/1M output; `1 USD = 93.0431 INR` RBI reference rate; assuming `350` input / `20` output tokens per call):
  - `1%` fallback (10 calls): `USD 0.001550` (`INR 0.1442`)
  - `5%` fallback (50 calls): `USD 0.007750` (`INR 0.7211`)
  - `10%` fallback (100 calls): `USD 0.015500` (`INR 1.4422`)
  - `100%` fallback (1,000 calls): `USD 0.155000` (`INR 14.4217`)

See [docs/cost_analysis.md](docs/cost_analysis.md) for exact formulas and source metadata.

### Evaluation Methodology
- **No Unverified 200-Message Accuracy Claim**: `data/input/support_messages_200.csv` has **no official ground-truth labels**, so no accuracy score is claimed on the 200-message dataset.
- **Limited Smoke Set (`MANUAL_EVAL_DATASET`)**: 24 manually reviewed standard examples (3 per intent) used as a baseline smoke regression check (`24/24`).
- **Internal Stress-Test Set (`INTERNAL_EVAL_DATASET`)**: 40 internal manually labeled examples (**not Beep's official labels**), kept separate from predictions in `data/output/evaluation/evaluation_dataset.csv`, covering standard, short, spelling-variation, overlapping-intent, and ambiguous messages. In offline deterministic mode (`ai_classifier=None`), accuracy is **75.00%** (`30/40`, macro F1 **0.7882**), with `19/40` unresolved typo/ambiguous cases explicitly flagged `needs_human_review=True`. See [docs/quality_assurance.md](docs/quality_assurance.md).

---

## Known Limitations

- **No Ground Truth on the 200-Message Dataset**: Corpus-wide precision/recall cannot be measured without official Beep labels.
- **No Live Gemini or WhatsApp Execution**: Live Gemini HTTP requests and `usageMetadata` were tested via mocked transports (`GeminiClassifier(..., transport=...)`), not live network calls; no live WhatsApp or automated Google Drive upload integration is implemented.
- **Offline Typo & Ambiguity Sensitivity**: Misspellings (`paymet`, `certficate`, `discunt`) and colloquial/underspecified queries (`kisto me`, `I paid yesterday and still waiting for help`) bypass regex rules and trigger `needs_human_review=True` when Gemini is unavailable.
- **Shared Deterministic Templates**: Selected messages with identical intent and language (`M001`/`M003` and `M033`/`M046`) receive identical policy-compliant replies when AI phrasing adaptation is disabled.

## What Broke During Development

1. **Python 3.11 F-String Backslash SyntaxError**: `src/evaluation/metrics.py` initially used a backslash inside an f-string expression (`f"{'true \\ pred':25s}"`), which failed collection under Python 3.11.18 and was fixed by binding `corner_label = "true / pred"` outside the f-string.
2. **`runpy` Double-Import Warning**: Running `python -m src.export.exporter` emitted a `RuntimeWarning` because `src/export/__init__.py` eagerly imported `exporter`. Fixed using lazy `__getattr__` exports in `src/export/__init__.py`.
3. **Policy String Normalization Bug**: `load_reply_policy()` stripped all spaces from `"5-7 working days"` (`"5-7workingdays"`), breaking template phrasing until corrected to normalize whitespace only around the hyphen.
4. **Hinglish Pronoun False Positive**: Matching bare `"me"` initially misclassified English messages like `"unsubscribe me"` and `"companies call me"` as Hinglish; narrowed to Hindi locative context (`"app me"`, `"course me"`, `"mein"`).
5. **`.gitignore` Deliverable Exclusion**: The initial `.gitignore` ignored `data/output/*`, which would exclude required deliverables from version control; updated to ignore only secrets/caches (`.env`, `.venv/`, `__pycache__/`, `.pytest_cache/`, `.DS_Store`).

## Approaches Discarded and Why

- **LLM-Only Classification for All 200 Messages**: Discarded to avoid unnecessary API cost, latency, and rate-limit failures on unambiguous bilingual patterns.
- **Unconstrained LLM Reply Generation**: Discarded because freeform generation can violate strict business rules (job promises, instant refunds, wrong prices, or >59 words); replaced with policy-parsed deterministic templates gated by `validate_reply()`.
- **Single-Keyword Rule Matching**: Discarded because bare keywords misclassify overlapping messages (`"module 3 locked even after payment"` vs. `payment_failed`; `"after certificate will companies call me"` vs. `certificate_not_received`; `"videos stopped loading"` vs. `stop_messages`).
- **Coercing Missing Token Metadata to `0`**: Discarded so missing `usageMetadata` is explicitly surfaced as `Unavailable` rather than disguised as zero token spend.
- **Adding Heavy Third-Party SDKs for Gemini HTTP**: Discarded in favor of Python stdlib `urllib.request` with `x-goog-api-key` headers and an injectable transport callable for zero-dependency mocked testing.

## Future Improvements

- Persist live `usageMetadata` automatically to `data/output/gemini_usage_log.json` whenever Gemini fallback handles ambiguous production messages.
- Expand fuzzy/phonetic Hinglish normalization or route `needs_human_review=True` messages directly to Gemini fallback and an agent review queue.
- Evaluate against an official labeled validation split if Beep provides ground-truth labels.
