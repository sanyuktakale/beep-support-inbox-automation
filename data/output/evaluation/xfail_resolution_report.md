# XFAIL Resolution Report (v2.0 -> v3.0 Diagnostic Regression)

> **Methodology Disclosure**: The 40-example `HO_01`–`HO_40` dataset (`holdout_dataset.csv`) was originally evaluated blindly on `frozen-v2.0-rules-hybrid` (`65.00%` accuracy, `14` fallback misses tracked as strict `XFAIL`). Once inspected to repair those 14 failure mechanisms, it became a **Diagnostic / Regression Benchmark** rather than an untouched holdout. See `fresh_holdout_report.md` for genuine post-upgrade evaluation on `56` unseen examples (`FH_01`–`FH_56`).

## 1. Aggregate Diagnostic Regression Comparison

| Metric | Frozen v2.0 (Pre-Fix) | Upgraded v3.0 (Current) | Delta |
|---|---:|---:|---:|
| Exact Matches | 26/40 (65.00%) | 40/40 (100.00%) | +14 |
| Macro F1 | 0.6438 | 1.0000 | +0.3562 |
| Deterministic Rule Coverage | 25.00% (10/40) | 60.00% (24/40) | +35.00% |
| Human-Review Fallback Rate | 75.00% (30/40) | 40.00% (16/40) | -35.00% |
| Documented XFAIL Errors | 14 | 0 | -14 |

## 2. Individual Resolution Audit (All 14 Formerly-XFAIL Cases)

| ID | True Intent | v3.0 Predicted | Source & Conf | Matched Rules | Review Required | Status |
|---|---|---|---:|---|---|---|
| `HO_03` | `payment_failed` | `payment_failed` | `rules` (0.94) | `payment_failed_and_deducted` | `False` | **RESOLVED** |
| `HO_05` | `payment_failed` | `payment_failed` | `rules` (0.94) | `payment_failed_and_deducted` | `False` | **RESOLVED** |
| `HO_07` | `refund_request` | `refund_request` | `rules` (0.95) | `refund_explicit, refund_general` | `False` | **RESOLVED** |
| `HO_08` | `refund_request` | `refund_request` | `rules` (0.95) | `refund_explicit` | `False` | **RESOLVED** |
| `HO_10` | `refund_request` | `refund_request` | `rules` (0.95) | `refund_explicit` | `False` | **RESOLVED** |
| `HO_14` | `certificate_not_received` | `certificate_not_received` | `rules` (0.92) | `certificate_delivery_and_download` | `False` | **RESOLVED** |
| `HO_20` | `login_issue` | `login_issue` | `rules` (0.92) | `login_and_auth_issues` | `False` | **RESOLVED** |
| `HO_21` | `course_access` | `course_access` | `rules` (0.91) | `course_and_content_access` | `False` | **RESOLVED** |
| `HO_25` | `course_access` | `course_access` | `rules` (0.91) | `course_and_content_access` | `False` | **RESOLVED** |
| `HO_32` | `job_guarantee_question` | `job_guarantee_question` | `rules` (0.93) | `job_guarantee_and_placement` | `False` | **RESOLVED** |
| `HO_33` | `job_guarantee_question` | `job_guarantee_question` | `rules` (0.93) | `job_guarantee_and_placement` | `False` | **RESOLVED** |
| `HO_35` | `job_guarantee_question` | `job_guarantee_question` | `rules` (0.93) | `job_guarantee_and_placement` | `False` | **RESOLVED** |
| `HO_36` | `stop_messages` | `stop_messages` | `rules` (0.95) | `stop_opt_out_phrases` | `False` | **RESOLVED** |
| `HO_37` | `stop_messages` | `stop_messages` | `rules` (0.95) | `stop_opt_out_phrases` | `False` | **RESOLVED** |
# Diagnostic / Regression Benchmark Full Breakdown (HO_01–HO_40)

> **Disclosure**: These metrics are measured on an **internally authored bilingual evaluation set** (`40` examples in `holdout_dataset.csv`), **NOT Beep's official labels**. Because `data/input/support_messages_200.csv` contains no official ground-truth labels, **no accuracy percentage is claimed on the 200-message dataset**.
> **Benchmark Discipline (v3.0-rules-hybrid)**: Development benchmark used during rule/normalization refinement (`INTERNAL_EVAL_DATASET`, 40 original examples preserved unchanged). Do NOT treat development accuracy as independent holdout accuracy.

## 1. Summary Metrics

- **Classifier Version**: `v3.0-rules-hybrid`
- **Sample Size**: 40 messages (5 per intent across all 8 official intents)
- **Exact Matches / Errors**: 40/40 exact, 0 errors
- **Accuracy**: 100.00%
- **Macro Precision / Recall / F1**: 1.0000 / 1.0000 / 1.0000
- **Weighted Precision / Recall / F1**: 1.0000 / 1.0000 / 1.0000
- **Deterministic Rule Coverage**: 24/40 (60.00%)
- **Human-Review Rate (`needs_human_review=True`)**: 16/40 (40.00%)
- **Classification Sources**: `{'rules': 24, 'fallback': 16}`

## 2. Performance by Language

| Language | Total | Correct | Accuracy | Rule Coverage Rate | Human-Review Rate |
|---|---:|---:|---:|---:|---:|
| `english` | 24 | 24 | 100.0% | 66.7% (16/24) | 33.3% (8/24) |
| `hinglish` | 16 | 16 | 100.0% | 50.0% (8/16) | 50.0% (8/16) |

## 3. Performance by Difficulty Slice

| Difficulty | Total | Correct | Accuracy | Rule Coverage Rate | Human-Review Rate |
|---|---:|---:|---:|---:|---:|
| `abbreviation` | 5 | 5 | 100.0% | 80.0% (4/5) | 20.0% (1/5) |
| `spelling_variation` | 4 | 4 | 100.0% | 25.0% (1/4) | 75.0% (3/4) |
| `negation` | 8 | 8 | 100.0% | 87.5% (7/8) | 12.5% (1/8) |
| `short` | 8 | 8 | 100.0% | 25.0% (2/8) | 75.0% (6/8) |
| `overlapping_intent` | 8 | 8 | 100.0% | 62.5% (5/8) | 37.5% (3/8) |
| `standard` | 7 | 7 | 100.0% | 71.4% (5/7) | 28.6% (2/7) |

## 4. Per-Intent Precision, Recall & F1

| Intent | Precision | Recall | F1 | Support |
|---|---:|---:|---:|---:|
| `payment_failed` | 1.0000 | 1.0000 | 1.0000 | 5 |
| `refund_request` | 1.0000 | 1.0000 | 1.0000 | 5 |
| `certificate_not_received` | 1.0000 | 1.0000 | 1.0000 | 5 |
| `login_issue` | 1.0000 | 1.0000 | 1.0000 | 5 |
| `course_access` | 1.0000 | 1.0000 | 1.0000 | 5 |
| `price_question` | 1.0000 | 1.0000 | 1.0000 | 5 |
| `job_guarantee_question` | 1.0000 | 1.0000 | 1.0000 | 5 |
| `stop_messages` | 1.0000 | 1.0000 | 1.0000 | 5 |

## 5. Confusion Matrix (Rows = True Intent, Columns = Predicted Intent)

| true \ pred | payment_failed | refund_request | certificate_not_received | login_issue | course_access | price_question | job_guarantee_question | stop_messages |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `payment_failed` | 5 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `refund_request` | 0 | 5 | 0 | 0 | 0 | 0 | 0 | 0 |
| `certificate_not_received` | 0 | 0 | 5 | 0 | 0 | 0 | 0 | 0 |
| `login_issue` | 0 | 0 | 0 | 5 | 0 | 0 | 0 | 0 |
| `course_access` | 0 | 0 | 0 | 0 | 5 | 0 | 0 | 0 |
| `price_question` | 0 | 0 | 0 | 0 | 0 | 5 | 0 | 0 |
| `job_guarantee_question` | 0 | 0 | 0 | 0 | 0 | 0 | 5 | 0 |
| `stop_messages` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 5 |

## 6. Error Analysis (Incorrect Predictions)

No incorrect predictions occurred on this benchmark.

## 7. Fallback & Human-Review Queue

| Message ID | Language | Difficulty | True Intent | Predicted | Source | Human Review | Message |
|---|---|---|---|---|---|---|---|
| `HO_02` | `hinglish` | `spelling_variation` | `payment_failed` | `payment_failed` | `fallback` | `True` | phonepe se pyment kra tha, bank se rs 249 kat gye pr receipt nhi aayi |
| `HO_04` | `english` | `short` | `payment_failed` | `payment_failed` | `fallback` | `True` | card declined |
| `HO_12` | `hinglish` | `spelling_variation` | `certificate_not_received` | `certificate_not_received` | `fallback` | `True` | assgnment sbmit kr diya, certifcate kb bhejoge |
| `HO_13` | `hinglish` | `negation` | `certificate_not_received` | `certificate_not_received` | `fallback` | `True` | exam clear ho gya fir bhi portal pe certificate show nahi kr rha |
| `HO_15` | `english` | `overlapping_intent` | `certificate_not_received` | `certificate_not_received` | `fallback` | `True` | I paid the extra exam fee, where do I download my verified certificate? |
| `HO_16` | `english` | `standard` | `login_issue` | `login_issue` | `fallback` | `True` | it says invalid credentials whenever I sign in with Google |
| `HO_19` | `english` | `short` | `login_issue` | `login_issue` | `fallback` | `True` | signin error |
| `HO_22` | `hinglish` | `spelling_variation` | `course_access` | `course_access` | `fallback` | `True` | recrded clas play nhi ho rhi, sirf buffering hoti h |
| `HO_24` | `english` | `short` | `course_access` | `course_access` | `fallback` | `True` | video blank |
| `HO_26` | `english` | `standard` | `price_question` | `price_question` | `fallback` | `True` | what is the total fee including GST for the Python track? |
| `HO_27` | `hinglish` | `abbreviation` | `price_question` | `price_question` | `fallback` | `True` | clg students k lie koi offer ya coupon h kya? |
| `HO_29` | `hinglish` | `short` | `price_question` | `price_question` | `fallback` | `True` | kitne paise? |
| `HO_30` | `hinglish` | `overlapping_intent` | `price_question` | `price_question` | `fallback` | `True` | kya 1499 me live doubt classes aur job portal access dono included hain? |
| `HO_34` | `english` | `short` | `job_guarantee_question` | `job_guarantee_question` | `fallback` | `True` | guaranteed job? |
| `HO_39` | `hinglish` | `short` | `stop_messages` | `stop_messages` | `fallback` | `True` | band karo |
| `HO_40` | `english` | `overlapping_intent` | `stop_messages` | `stop_messages` | `fallback` | `True` | already bought the course from another number, please stop sending reminder offers |

## 8. Limitations & Recommendations

- **Small internal sample (40 examples)**: Designed to stress-test English, Hinglish, abbreviations, typos, negation, short fragments, and overlapping contexts; not a statistically representative sample of Beep's production traffic and **not official Beep labels**.
- **Offline deterministic mode**: Evaluation ran without live Gemini API calls (`ai_classifier=None`), so messages outside deterministic regex rules trigger `source="fallback"` and `needs_human_review=True`.
- **Human review recommendation**: Any message returning `needs_human_review=True` (`source="fallback"`) when Gemini is unavailable should be routed to Gemini AI fallback or a human support agent rather than relying solely on heuristic fallback.
