# System Architecture – Pehla Kadam Support Inbox Automation

## 1. Overview & Design Principles

The **Pehla Kadam Support Inbox Automation** system processes customer support messages written in English, Hinglish, or mixed language through six modular stages:

1. **Deterministic-First, AI-Fallback Classification**: Clear messages are resolved locally using precedence-ordered rules before calling Gemini, minimizing cost, latency, and hallucination risk.
2. **Policy-Controlled Reply Generation**: Replies use deterministic templates parameterized from `policies/reply_policy.txt` and must pass automated validation before approval.
3. **Auditability & Data Integrity**: The source dataset (`data/input/support_messages_200.csv`) is never modified, original `message_id` ordering is preserved end-to-end, and missing API usage metadata is never fabricated or coerced to zero.

## 2. End-to-End Architecture Flowchart

```mermaid
flowchart TD
    A["Input CSV<br/>data/input/support_messages_200.csv"] --> B["Input Validation<br/>src/processing/csv_reader.py"]
    B --> C["Text Normalization<br/>src/classification/rules.py"]
    C --> D{"Deterministic Rules Match?"}
    D -- "Yes (200/200 in assignment run)" --> E["Validate Approved Intent<br/>8 Official Labels"]
    D -- "No (Ambiguous / Typos)" --> F{"Gemini API Configured?"}
    F -- "Yes" --> G["Gemini AI Fallback<br/>src/classification/ai_classifier.py"]
    G --> H{"Valid JSON & Official Intent?"}
    H -- "Yes" --> E
    H -- "No / API Error" --> I["Explicit Fallback + Human Review Flag<br/>needs_human_review = True"]
    F -- "No" --> I
    I --> E
    E --> J["Phase 3 Output<br/>data/output/classifications.csv"]
    J --> K["Reply Generation (10 Selected IDs)<br/>src/replies/reply_generator.py"]
    P["Company Policy<br/>policies/reply_policy.txt"] --> K
    K --> L["Policy Validation Gate<br/>src/replies/policy_validator.py"]
    L --> M["Phase 4 Output<br/>data/output/draft_replies_10.csv"]
    M --> N["Export Engine & Cost Calculator<br/>src/export/exporter.py + cost_calculator.py"]
    J --> N
    A --> N
    Q["Pricing Config<br/>src/config/gemini_pricing.json"] --> N
    N --> O["Deliverables in data/output/<br/>beep_submission.csv, support_results.xlsx,<br/>support_results.csv, cost_report.csv,<br/>cost_scenarios.csv, cost_analysis.md"]
```

## 3. Component Breakdown

### 3.1 Input CSV
- **Path**: `data/input/support_messages_200.csv`
- **Schema**: `message_id`, `received_at`, `message` (200 customer messages in English, Hinglish, and mixed-language SMS/WhatsApp style).
- **Immutability**: Opened strictly in read-only mode across all phases.

### 3.2 Input Validation (`src/processing/csv_reader.py`)
`read_support_messages()` enforces strict schema and content invariants before any downstream processing runs:
- Verifies the CSV file exists and is readable.
- Verifies required columns (`message_id`, `received_at`, `message`) are present and rejects malformed rows with extra columns.
- Rejects empty `message_id`, empty `received_at`, or whitespace-only `message` values.
- Rejects duplicate `message_id` entries.
- Enforces the exact expected row count (`200` by default) while preserving original `message_id` and `message` text verbatim in original order.

### 3.3 Text Normalization (`src/classification/normalization.py`)
`normalize_text()` prepares a temporary matching string without mutating the original message stored on `SupportMessage`:
- Normalizes curly quotes/apostrophes (`’` → `'`, `“`/`”` → `"`), collapses repeated whitespace, and lowercases text.
- `collapse_repeated_chars()` collapses runs of 3+ repeated alphabetical characters (`"stoooop"` → `"stop"`, `"helloooo"` → `"hello"`) while keeping legitimate doubles (`"cannot"`, `"baad"`, `"fee"`).
- Expands contextual Hinglish shorthand (`"kya h"` → `"kya hai"`, `"ke bad"` → `"ke baad"`) and word-boundary-aware typo/Hinglish aliases (`paymet` → `payment`, `refnd` → `refund`, `certficate` → `certificate`, `kisto` → `installment`, `nhi` → `nahi`, `rha` → `raha`, `gya` → `gaya`) while preserving negations (`not`, `dont`, `nahi`, `mat`).

### 3.4 Intent Evidence Extraction & Deterministic Classification (`src/classification/evidence.py` & `rules.py`)
`extract_intent_evidence()` extracts positive keywords, context phrases, negative exclusion phrases, and domain clue buckets (payment/amounts, course/modules, auth/OTP, refund/cancellation, certificate/test, career/placement, pricing/discount/installments, and opt-out clues) along with per-intent provisional scores.

`classify_with_rules()` evaluates compiled regex patterns and negative exclusions in explicit precedence order across the 8 approved intents (`ALLOWED_INTENTS` in `src/config/settings.py`):
1. `stop_messages`: Explicit opt-out phrases (`unsubscribe`, `remove my number`, `mat bhejo message`, `don't ping me ...`) and standalone/greeting-wrapped `STOP` (preventing false triggers on phrases like `"videos stopped loading"`).
2. `refund_request` (explicit) & `payment_failed`: Separates accidental-purchase/cancellation/refund requests from payment/transaction failures, pending payments, and `"paisa kat gaya"` / amount-deducted-without-access messages—without blindly matching bare `"payment"`.
3. `job_guarantee_question` before `certificate_not_received`: Routes `"after certificate will companies call me"` and `"Kya milega course ke baad career me?"` to `job_guarantee_question` rather than matching `"certificate"` out of context.
4. `login_issue`: OTP not arriving, `"user not found"`, `"user invalid"`, `"account khul nahi raha"`, forgot password / no reset email, login loops, and auto-logout.
5. `course_access`: `"module 3 locked even after payment"`, videos not loading, missing audio, and `"course khul nahi raha"`.
6. `price_question`: Course price/fees, student discounts, discount codes, EMI/installment options, and expensive complaints.

### 3.5 Confidence Calibration, Gemini Fallback & Audit Output (`src/classification/classifier.py`)
`HybridClassifier.classify_decision()` returns a `ClassificationDecision` (`intent`, `confidence`, `matched_rules`, `evidence`, `source`, `needs_human_review`, `reason`) converted cleanly to backward-compatible `ClassificationResult`:
- Deterministic rules meeting `RULES_CONFIDENCE_THRESHOLD` (`0.75`) return `source="rules"` and `needs_human_review=False` without calling Gemini.
- Unresolved or low-confidence messages route to `GeminiClassifier` (`ai_classifier.py`) when configured, enforcing JSON output and `validate_intent()`.
- When Gemini is unavailable or errors, `_select_provisional_intent()` selects an approved provisional intent from extracted evidence clues (without unconditionally defaulting to `course_access`), assigns low confidence (`0.15`–`0.65`), sets `source="fallback"` and `needs_human_review=True`, and records an explicit reason.
- All 200 original message audit details are written to `data/output/classification_audit_200.csv` without altering `data/output/beep_submission.csv`.

### 3.6 Reply Generation (`src/replies/reply_generator.py`)
Generates draft replies for the 10 selected message IDs (`M017`, `M023`, `M005`, `M006`, `M089`, `M003`, `M046`, `M004`, `M033`, `M001`):
- Reads `data/output/classifications.csv` and verifies all 10 IDs exist in `support_messages_200.csv` and cover all 8 intents without altering Phase 3 classifications.
- `detect_language()` detects `hinglish` vs. `english` (using Hinglish lexical markers while avoiding English false positives such as pronoun `"me"` in `"unsubscribe me"`).
- Builds deterministic replies parameterized directly from `ReplyPolicy` parsed from `policies/reply_policy.txt`. An optional `language_adapter` hook supports Gemini phrasing polish, still gated by `validate_reply()`.

### 3.7 Policy Validation (`src/replies/policy_validator.py`)
`load_reply_policy()` parses rules and thresholds from `policies/reply_policy.txt` at runtime, and `validate_reply()` / `validate_reply_batch()` enforce:
- Maximum `59` words (`< 60` words), non-empty reply, zero emojis.
- `stop_messages`: Single-line unsubscribe confirmation only, no questions or extra offers.
- `payment_failed`: States `5-7 working days` auto-reversal, requests `UPI transaction ID`, forbids instant refund promises.
- `refund_request`: States `7 days` and `< 30%` watched rule plus `course switch`, and blocks assumed eligibility when customer purchase date or watched percentage is missing.
- `certificate_not_received`: States `24 hours` issuance and `48 hours` name-correction timelines.
- `job_guarantee_question`: Prohibits affirmative job/placement/internship guarantees while explaining skills, practice, and certificate.
- `price_question`: Verifies `Rs 249` regular price, `Rs 1,499` Data Analytics Pro, no discount codes, and EMI unavailable.

### 3.8 Cost Calculation (`src/export/cost_calculator.py`)
- Loads model rates and RBI USD/INR exchange rate from `src/config/gemini_pricing.json` (`USD_TO_INR_RATE` env override supported).
- Aggregates `APIUsageRecord` entries parsed from Gemini `usageMetadata`, deduplicating retries by `request_id` and separating failed requests from `successful_requests`.
- Explicitly labels missing token metadata as `Unavailable` (never `0`), separates `free_tier_actual` from `paid_tier_estimate`, and provides `estimate_cost_per_1000_messages()` for reproducible scenario modeling.

### 3.9 Export Engine (`src/export/exporter.py`)
Combines original messages, Phase 3 classifications, Phase 4 replies, policy validation results, and cost metrics into:
- `data/output/beep_submission.csv` (strict 3-column submission CSV: `message_id,intent,draft_reply`, 200 rows, 10 populated, 190 blank, validated via `validate_submission_csv`).
- `data/output/support_results.xlsx` (4 formatted worksheets: `Support Inbox`, `Intent Summary`, `Reply Review`, `API Cost Report`).
- `data/output/support_results.csv` (6-column audit CSV) and `data/output/final_submission.csv`.
- `data/output/cost_report.csv`, `data/output/cost_scenarios.csv`, `data/output/cost_analysis.md`, and `data/output/phase5_summary.txt`.

### 3.10 Testing Architecture (`tests/`)
- `tests/test_normalization.py`: Typo/shorthand normalization, repeated character collapsing, negation preservation, and word boundaries.
- `tests/test_classification_upgrade.py`: Regression tests for all 10 known benchmark gaps, misspellings, Hinglish shorthand, negations, precedence boundaries, single-word/ambiguous/unknown messages, `ClassificationDecision`, and 200-message audit CSV.
- `tests/test_classifier.py`: Bilingual rules, precedence/ambiguity, CSV validation, mocked Gemini error/invalid-label handling, secret redaction, 200-message pipeline.
- `tests/test_policy.py`: Policy file parsing and every compliance check.
- `tests/test_replies.py`: English/Hinglish reply generation across all 8 intents, duplicate/missing inputs, policy rejection.
- `tests/test_cost_calculator.py`: Token math, USD/INR conversion, retry deduplication, failed/zero requests, missing metadata, invalid pricing inputs, scenario reports.
- `tests/test_exporter.py`: 4-sheet Excel workbook formatting/formulas, 0-count intent summary, CSV multiline quoting, policy failure highlighting.
- `tests/test_beep_submission.py`: 3-column schema, shuffled-input ID join, duplicate/missing/mismatch/policy rejections.
- `tests/test_evaluation.py`: Internal 40-example evaluation pipeline, confusion matrix, macro/weighted F1, human-review flagging.
- `tests/test_pipeline.py`: End-to-end integration, CLI entrypoints, failure halting regressions, and opt-in live Gemini smoke test (`RUN_LIVE_GEMINI_SMOKE=1`).
