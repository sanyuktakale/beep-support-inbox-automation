# Classification Evaluation Report

> **Disclosure**: These metrics are measured on a **small internal manually labeled evaluation set** (`40` examples in `evaluation_dataset.csv`), **NOT Beep's official labels**. Because `data/input/support_messages_200.csv` contains no official ground-truth labels, **no accuracy percentage is claimed on the 200-message dataset**.

## 1. Summary Metrics

- **Sample Size**: 40 messages (5 per intent across all 8 official intents)
- **Exact Matches**: 30/40
- **Accuracy**: 75.00%
- **Macro Precision / Recall / F1**: 0.9167 / 0.7500 / 0.7882
- **Weighted Precision / Recall / F1**: 0.9167 / 0.7500 / 0.7882
- **Classification Sources**: `{'rules': 21, 'fallback': 19}`
- **Flagged for Human Review (`needs_human_review=True`)**: 19/40

## 2. Performance by Difficulty Slice

| Difficulty | Total | Correct | Accuracy | Fallback / Human Review |
|---|---:|---:|---:|---:|
| `standard` | 13 | 13 | 100.0% | 0 |
| `overlapping_intent` | 4 | 4 | 100.0% | 0 |
| `spelling_variation` | 8 | 3 | 37.5% | 8 |
| `short` | 8 | 8 | 100.0% | 4 |
| `ambiguous` | 7 | 2 | 28.6% | 7 |

## 3. Per-Class Metrics

| Intent | Precision | Recall | F1 | Support |
|---|---:|---:|---:|---:|
| `payment_failed` | 1.0000 | 0.8000 | 0.8889 | 5 |
| `refund_request` | 1.0000 | 0.8000 | 0.8889 | 5 |
| `certificate_not_received` | 1.0000 | 0.8000 | 0.8889 | 5 |
| `login_issue` | 1.0000 | 0.8000 | 0.8889 | 5 |
| `course_access` | 0.3333 | 1.0000 | 0.5000 | 5 |
| `price_question` | 1.0000 | 0.6000 | 0.7500 | 5 |
| `job_guarantee_question` | 1.0000 | 0.6000 | 0.7500 | 5 |
| `stop_messages` | 1.0000 | 0.6000 | 0.7500 | 5 |

## 4. Confusion Matrix (Rows = True Intent, Columns = Predicted Intent)

| true \ pred | payment_failed | refund_request | certificate_not_received | login_issue | course_access | price_question | job_guarantee_question | stop_messages |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `payment_failed` | 4 | 0 | 0 | 0 | 1 | 0 | 0 | 0 |
| `refund_request` | 0 | 4 | 0 | 0 | 1 | 0 | 0 | 0 |
| `certificate_not_received` | 0 | 0 | 4 | 0 | 1 | 0 | 0 | 0 |
| `login_issue` | 0 | 0 | 0 | 4 | 1 | 0 | 0 | 0 |
| `course_access` | 0 | 0 | 0 | 0 | 5 | 0 | 0 | 0 |
| `price_question` | 0 | 0 | 0 | 0 | 2 | 3 | 0 | 0 |
| `job_guarantee_question` | 0 | 0 | 0 | 0 | 2 | 0 | 3 | 0 |
| `stop_messages` | 0 | 0 | 0 | 0 | 2 | 0 | 0 | 3 |

## 5. Misclassified, Fallback & Human-Review Cases

| Eval ID | Difficulty | True Intent | Predicted | Source | Human Review | Message |
|---|---|---|---|---|---|---|
| `IE_03` | `spelling_variation` | `payment_failed` | `payment_failed` | `fallback` | `True` | paymet pending dikha rha hai, paisa kat gya |
| `IE_05` | `ambiguous` | `payment_failed` | `course_access` | `fallback` | `True` | I paid yesterday and still waiting for help |
| `IE_08` | `spelling_variation` | `refund_request` | `course_access` | `fallback` | `True` | refnd proces kya h? 2 din phle liya tha |
| `IE_13` | `spelling_variation` | `certificate_not_received` | `course_access` | `fallback` | `True` | certficate download link not wrking |
| `IE_14` | `short` | `certificate_not_received` | `certificate_not_received` | `fallback` | `True` | certificate? |
| `IE_15` | `ambiguous` | `certificate_not_received` | `certificate_not_received` | `fallback` | `True` | certificate pe name spelling galat hai, correction chahiye |
| `IE_18` | `spelling_variation` | `login_issue` | `login_issue` | `fallback` | `True` | otp nhi aa rha logn ke liye |
| `IE_19` | `short` | `login_issue` | `login_issue` | `fallback` | `True` | otp? |
| `IE_20` | `ambiguous` | `login_issue` | `course_access` | `fallback` | `True` | new phone pe account khul nahi raha, user invalid bol raha |
| `IE_23` | `spelling_variation` | `course_access` | `course_access` | `fallback` | `True` | vedios load nhi ho rhi lesson 2 ki |
| `IE_24` | `short` | `course_access` | `course_access` | `fallback` | `True` | locked |
| `IE_25` | `ambiguous` | `course_access` | `course_access` | `fallback` | `True` | Sir app me kuch dikh nahi raha, problem ho raha hai |
| `IE_28` | `spelling_variation` | `price_question` | `course_access` | `fallback` | `True` | studnt discunt milega kya? |
| `IE_29` | `short` | `price_question` | `price_question` | `fallback` | `True` | price? |
| `IE_30` | `ambiguous` | `price_question` | `course_access` | `fallback` | `True` | Bhai kisto me de sakte hain kya 1499? |
| `IE_33` | `spelling_variation` | `job_guarantee_question` | `course_access` | `fallback` | `True` | internshp dilwaoge kya course ke bad? |
| `IE_35` | `ambiguous` | `job_guarantee_question` | `course_access` | `fallback` | `True` | Kya milega course ke baad career me? |
| `IE_38` | `spelling_variation` | `stop_messages` | `course_access` | `fallback` | `True` | pls unsubcribe my numbr |
| `IE_40` | `ambiguous` | `stop_messages` | `course_access` | `fallback` | `True` | please don't ping me on whatsapp again |

## 6. Limitations & Recommendations

- **Small internal sample (40 examples)**: Designed to stress-test typos, short fragments, overlapping contexts, and genuine ambiguity; not a statistically representative sample of Beep's production traffic and **not official Beep labels**.
- **Offline deterministic mode**: Evaluation ran without live Gemini API calls (`ai_classifier=None`), so messages falling outside deterministic regex rules trigger `source="fallback"` and `needs_human_review=True`.
- **Human review recommendation**: Any message returning `needs_human_review=True` (`source="fallback"`) when Gemini is unavailable—or genuinely underspecified messages such as `"I paid yesterday and still waiting for help"` or `"Sir app me kuch dikh nahi raha"`—should be routed to Gemini AI fallback or a human support agent rather than relying solely on heuristic fallback.
