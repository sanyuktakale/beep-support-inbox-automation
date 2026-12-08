# Quality Assurance Report – Pehla Kadam Support Inbox Automation

## 1. Test Execution Summary

All automated tests run via `pytest` without requiring a live Gemini API key or triggering paid API calls:

- **Command**: `.venv/bin/python -m pytest tests/ -v`
- **Result**: **115 passed, 1 skipped, 0 failed** (116 total collected in `0.55s`)
- **Skipped Test**: `tests/test_pipeline.py::test_optional_live_gemini_smoke` — intentionally skipped unless `RUN_LIVE_GEMINI_SMOKE=1` and `GEMINI_API_KEY` are explicitly set.

## 2. Test Coverage Areas

| Test Module | Count | Coverage Areas |
|---|---:|---|
| `tests/test_classifier.py` | 49 | All 8 intents (English, Hinglish, mixed wrappers), payment vs. course-access & certificate vs. job-guarantee precedence, `"stopped"` false-positive guard, CSV schema/duplicate/empty validation, mocked Gemini error & invalid-label rejection, API key `repr` redaction, 200-row Phase 3 run |
| `tests/test_policy.py` | 10 | Runtime loading of `policies/reply_policy.txt`, word count (`<= 59`), empty/emoji checks, 5–7 working days & UPI ID, refund eligibility uncertainty, 24h/48h certificate rules, job guarantee prohibition, pricing accuracy, one-line `STOP`, batch duplicate/count checks |
| `tests/test_replies.py` | 20 | English & Hinglish reply generation across all 8 intents, pronoun `"me"` language detection fix, duplicate/missing inputs, optional adapter policy violation rejection, 10-message Phase 4 pipeline |
| `tests/test_cost_calculator.py` | 9 | Token math, USD-to-INR conversion, retry deduplication, failed request separation, zero-request handling, missing `usageMetadata` protection, invalid pricing inputs, `cost_scenarios.csv` & `cost_analysis.md` generation |
| `tests/test_exporter.py` | 5 | 4-sheet Excel workbook structure & formatting, `final_submission.csv` 3-col validator, 0-count intent summary, UTF-8 multiline CSV round-trip, policy failure highlighting, duplicate ID rejection |
| `tests/test_beep_submission.py` | 7 | Exact `message_id,intent,draft_reply` schema, 200 rows (10 populated / 190 blank), shuffled-input join by `message_id`, duplicate/missing/mismatch rejections, policy/word-count/emoji gates, `--beep-only` CLI, preservation of `support_results.csv` |
| `tests/test_evaluation.py` | 5 | 40-example internal evaluation dataset coverage, ground-truth separation, evaluation artifact outputs, difficult overlapping/short/ambiguous regressions, `needs_human_review` flagging |
| `tests/test_pipeline.py` | 10 passed, 1 skipped | End-to-end 200-message `--full` pipeline, individual Phase 3–5 CLIs, 24-example smoke metrics, empty/malformed CSV halting, secret non-logging (`caplog`), API failure/duplicate/mismatch regressions |

## 3. Evaluation Dataset & Ground-Truth Disclosure

> **Important Disclosure**: `data/input/support_messages_200.csv` has **no official ground-truth labels**, so **no measured accuracy percentage is claimed on the 200-message production corpus**.

To evaluate classification quality reproducibly without inventing ground truth, an internal manually labeled benchmark (`INTERNAL_EVAL_DATASET` in `src/evaluation/metrics.py`, exported to `data/output/evaluation/evaluation_dataset.csv`) was created:
- **Sample Size**: **40 examples** (5 per intent across all 8 official intents)
- **Important Status**: Small internal manually labeled evaluation set, **not Beep's official labels**
- **Ground-Truth Separation**: `evaluation_dataset.csv` stores ground-truth `true_intent` labels only (no `predicted_intent` column); predictions are generated independently and evaluated separately
- **Slices Covered**: `standard` (13), `short` (8), `spelling_variation` (8), `overlapping_intent` (4), `ambiguous` (7)

## 4. Classification Metrics (40-Example Internal Evaluation Set)

Measured in offline deterministic mode (`ai_classifier=None`, `raise_on_ai_error=False`) via `.venv/bin/python -m src.evaluation.metrics`:

- **Exact Matches / Accuracy**: `30 / 40` (**75.00%**)
- **Macro Precision / Recall / F1**: `0.9167 / 0.7500 / 0.7882`
- **Weighted Precision / Recall / F1**: `0.9167 / 0.7500 / 0.7882`
- **Classification Sources**: `rules: 21`, `fallback: 19`
- **Flagged for Human Review (`needs_human_review=True`)**: `19 / 40`
- **Accuracy by Difficulty Slice**:
  - `standard`: `13/13` (**100.0%**)
  - `overlapping_intent`: `4/4` (**100.0%**)
  - `short`: `8/8` (**100.0%**, 4 via heuristic fallback)
  - `spelling_variation`: `3/8` (**37.5%**)
  - `ambiguous`: `2/7` (**28.6%**)

Full per-class precision/recall/F1 and the 8×8 confusion matrix are recorded in `data/output/evaluation/evaluation_metrics.json`, `data/output/evaluation/confusion_matrix.csv`, and `data/output/evaluation/evaluation_report.md`.

## 5. Policy Validation Results (Phase 4 & Phase 5)

All 10 selected messages (`M017`, `M023`, `M005`, `M006`, `M089`, `M003`, `M046`, `M004`, `M033`, `M001`) generated non-empty replies (2 English, 8 Hinglish) and passed `validate_reply()` and `validate_reply_batch()`:
- **Approved**: `10 / 10` (`0` policy failures)
- **Word counts**: `11` to `40` words (all `< 60` words)
- **Emojis**: `0`
- **Intent coverage**: All 8 official intents covered; every reply intent matches its Phase 3 classification.

## 6. Known Limitations

1. **No Ground Truth on 200-Message Input**: True accuracy on `data/input/support_messages_200.csv` cannot be measured without official Beep labels.
2. **Offline Rule Sensitivity to Typos & Underspecified Messages**: As shown by the 40-example internal evaluation (`75.00%` offline accuracy), unseen misspellings (`paymet`, `certficate`, `discunt`) and colloquial/underspecified phrasing (`kisto me`, `I paid yesterday and still waiting for help`) miss deterministic regex rules and fall back with `needs_human_review=True`.
3. **Template Reuse**: Pairs sharing the same intent and language (`M001`/`M003` and `M033`/`M046`) receive identical policy-compliant deterministic templates when AI language adaptation is off.

## 7. What Was Not Tested Live

- **Live Gemini API Network Calls**: No `GEMINI_API_KEY` was configured and sandbox network access is disabled during tests; Gemini HTTP requests, timeouts, error responses, invalid label rejection, and `usageMetadata` parsing were verified using mocked transports (`GeminiClassifier(..., transport=...)`).
- **Live Google Sheets Import**: CSV UTF-8 encoding, quoting of commas/newlines, and `.xlsx` structure were verified locally via `csv.DictReader`, `pandas`, and `openpyxl`, without uploading customer data to Google Drive.
