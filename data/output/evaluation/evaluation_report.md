# Classification Evaluation Report

> **Disclosure**: These metrics are measured on an **internally authored bilingual evaluation set** (`40` examples in `evaluation_dataset.csv`), **NOT Beep's official labels**. Because `data/input/support_messages_200.csv` contains no official ground-truth labels, **no accuracy percentage is claimed on the 200-message dataset**.
> **Benchmark Discipline (v3.0-rules-hybrid)**: Development benchmark used during rule/normalization refinement (`INTERNAL_EVAL_DATASET`, 40 original examples preserved unchanged). Do NOT treat development accuracy as independent holdout accuracy.

## 1. Summary Metrics

- **Classifier Version**: `v3.0-rules-hybrid`
- **Sample Size**: 40 messages (5 per intent across all 8 official intents)
- **Exact Matches / Errors**: 40/40 exact, 0 errors
- **Accuracy**: 100.00%
- **Macro Precision / Recall / F1**: 1.0000 / 1.0000 / 1.0000
- **Weighted Precision / Recall / F1**: 1.0000 / 1.0000 / 1.0000
- **Deterministic Rule Coverage**: 38/40 (95.00%)
- **Human-Review Rate (`needs_human_review=True`)**: 2/40 (5.00%)
- **Classification Sources**: `{'rules': 38, 'fallback': 2}`

## 2. Performance by Language

| Language | Total | Correct | Accuracy | Rule Coverage Rate | Human-Review Rate |
|---|---:|---:|---:|---:|---:|
| `english` | 23 | 23 | 100.0% | 95.7% (22/23) | 4.3% (1/23) |
| `hinglish` | 17 | 17 | 100.0% | 94.1% (16/17) | 5.9% (1/17) |

## 3. Performance by Difficulty Slice

| Difficulty | Total | Correct | Accuracy | Rule Coverage Rate | Human-Review Rate |
|---|---:|---:|---:|---:|---:|
| `standard` | 13 | 13 | 100.0% | 100.0% (13/13) | 0.0% (0/13) |
| `overlapping_intent` | 4 | 4 | 100.0% | 100.0% (4/4) | 0.0% (0/4) |
| `spelling_variation` | 8 | 8 | 100.0% | 100.0% (8/8) | 0.0% (0/8) |
| `short` | 8 | 8 | 100.0% | 100.0% (8/8) | 0.0% (0/8) |
| `ambiguous` | 7 | 7 | 100.0% | 71.4% (5/7) | 28.6% (2/7) |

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
| `IE_05` | `english` | `ambiguous` | `payment_failed` | `payment_failed` | `fallback` | `True` | I paid yesterday and still waiting for help |
| `IE_25` | `hinglish` | `ambiguous` | `course_access` | `course_access` | `fallback` | `True` | Sir app me kuch dikh nahi raha, problem ho raha hai |

## 8. Limitations & Recommendations

- **Small internal sample (40 examples)**: Designed to stress-test English, Hinglish, abbreviations, typos, negation, short fragments, and overlapping contexts; not a statistically representative sample of Beep's production traffic and **not official Beep labels**.
- **Offline deterministic mode**: Evaluation ran without live Gemini API calls (`ai_classifier=None`), so messages outside deterministic regex rules trigger `source="fallback"` and `needs_human_review=True`.
- **Human review recommendation**: Any message returning `needs_human_review=True` (`source="fallback"`) when Gemini is unavailable should be routed to Gemini AI fallback or a human support agent rather than relying solely on heuristic fallback.
