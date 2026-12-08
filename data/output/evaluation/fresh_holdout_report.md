# Fresh Independent Holdout Benchmark Evaluation Report (56 New Messages)

> **Disclosure**: These metrics are measured on an **internally authored bilingual evaluation set** (`56` examples in `fresh_holdout_dataset.csv`), **NOT Beep's official labels**. Because `data/input/support_messages_200.csv` contains no official ground-truth labels, **no accuracy percentage is claimed on the 200-message dataset**.
> **Benchmark Discipline (v3.0-rules-hybrid)**: Independent frozen-classifier evaluation only (`rules.py`, `normalization.py`, and `evidence.py` were frozen prior to evaluating this set and were never tuned on these messages).

## 1. Summary Metrics

- **Classifier Version**: `v3.0-rules-hybrid`
- **Sample Size**: 56 messages (7 per intent across all 8 official intents)
- **Exact Matches / Errors**: 24/56 exact, 32 errors
- **Accuracy**: 42.86%
- **Macro Precision / Recall / F1**: 0.5286 / 0.4286 / 0.4246
- **Weighted Precision / Recall / F1**: 0.5286 / 0.4286 / 0.4246
- **Deterministic Rule Coverage**: 9/56 (16.07%)
- **Human-Review Rate (`needs_human_review=True`)**: 47/56 (83.93%)
- **Classification Sources**: `{'fallback': 47, 'rules': 9}`

## 2. Performance by Language

| Language | Total | Correct | Accuracy | Rule Coverage Rate | Human-Review Rate |
|---|---:|---:|---:|---:|---:|
| `english` | 31 | 13 | 41.9% | 9.7% (3/31) | 90.3% (28/31) |
| `hinglish` | 25 | 11 | 44.0% | 24.0% (6/25) | 76.0% (19/25) |

## 3. Performance by Difficulty Slice

| Difficulty | Total | Correct | Accuracy | Rule Coverage Rate | Human-Review Rate |
|---|---:|---:|---:|---:|---:|
| `standard` | 8 | 5 | 62.5% | 12.5% (1/8) | 87.5% (7/8) |
| `spelling_variation` | 8 | 4 | 50.0% | 12.5% (1/8) | 87.5% (7/8) |
| `negation` | 8 | 5 | 62.5% | 12.5% (1/8) | 87.5% (7/8) |
| `abbreviation` | 8 | 6 | 75.0% | 37.5% (3/8) | 62.5% (5/8) |
| `short` | 8 | 0 | 0.0% | 0.0% (0/8) | 100.0% (8/8) |
| `overlapping_intent` | 8 | 3 | 37.5% | 37.5% (3/8) | 62.5% (5/8) |
| `ambiguous` | 8 | 1 | 12.5% | 0.0% (0/8) | 100.0% (8/8) |

## 4. Per-Intent Precision, Recall & F1

| Intent | Precision | Recall | F1 | Support |
|---|---:|---:|---:|---:|
| `payment_failed` | 0.6667 | 0.2857 | 0.4000 | 7 |
| `refund_request` | 0.8000 | 0.5714 | 0.6667 | 7 |
| `certificate_not_received` | 0.8000 | 0.5714 | 0.6667 | 7 |
| `login_issue` | 0.1765 | 0.4286 | 0.2500 | 7 |
| `course_access` | 0.5000 | 0.7143 | 0.5882 | 7 |
| `price_question` | 0.2857 | 0.5714 | 0.3810 | 7 |
| `job_guarantee_question` | 1.0000 | 0.2857 | 0.4444 | 7 |
| `stop_messages` | 0.0000 | 0.0000 | 0.0000 | 7 |

## 5. Confusion Matrix (Rows = True Intent, Columns = Predicted Intent)

| true \ pred | payment_failed | refund_request | certificate_not_received | login_issue | course_access | price_question | job_guarantee_question | stop_messages |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `payment_failed` | 2 | 0 | 0 | 2 | 2 | 1 | 0 | 0 |
| `refund_request` | 0 | 4 | 0 | 1 | 0 | 2 | 0 | 0 |
| `certificate_not_received` | 0 | 0 | 4 | 2 | 0 | 1 | 0 | 0 |
| `login_issue` | 0 | 0 | 0 | 3 | 2 | 2 | 0 | 0 |
| `course_access` | 0 | 0 | 0 | 2 | 5 | 0 | 0 | 0 |
| `price_question` | 1 | 0 | 1 | 0 | 1 | 4 | 0 | 0 |
| `job_guarantee_question` | 0 | 0 | 0 | 1 | 0 | 4 | 2 | 0 |
| `stop_messages` | 0 | 1 | 0 | 6 | 0 | 0 | 0 | 0 |

## 6. Error Analysis (Incorrect Predictions)

| Message ID | True Label | Predicted Label | Source | Matched Rules | Why Rule Failed | Proposed Correction |
|---|---|---|---|---|---|---|
| `FH_02` | `payment_failed` | `course_access` | `fallback` | `none` | No deterministic rule matched normalized text 'pytm se pese kategye par dashboard abhi bhi locked bata raha h'; offline fallback scored provisional evidence [course:locked] toward 'course_access' (confidence=0.44, needs_human_review=True) instead of 'payment_failed'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'payment_failed' matching 'pytm se pese kategye par dashboard abhi bhi locked bata raha h', or route to Gemini fallback. |
| `FH_03` | `payment_failed` | `price_question` | `fallback` | `none` | No deterministic rule matched normalized text 'receipt never generated even though bank sms confirms rs 1,499 debit'; offline fallback scored provisional evidence [pricing:price_fee] toward 'price_question' (confidence=0.44, needs_human_review=True) instead of 'payment_failed'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'payment_failed' matching 'receipt never generated even though bank sms confirms rs 1,499 debit', or route to Gemini fallback. |
| `FH_05` | `payment_failed` | `login_issue` | `fallback` | `none` | No deterministic rule matched normalized text 'paisa fasa'; offline fallback scored provisional evidence [none] toward 'login_issue' (confidence=0.15, needs_human_review=True) instead of 'payment_failed'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'payment_failed' matching 'paisa fasa', or route to Gemini fallback. |
| `FH_06` | `payment_failed` | `course_access` | `fallback` | `none` | No deterministic rule matched normalized text 'course kholne jata hu toh checkout dubara khul jata hai jabki pay kar chuka'; offline fallback scored provisional evidence [course:course_module] toward 'course_access' (confidence=0.44, needs_human_review=True) instead of 'payment_failed'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'payment_failed' matching 'course kholne jata hu toh checkout dubara khul jata hai jabki pay kar chuka', or route to Gemini fallback. |
| `FH_07` | `payment_failed` | `login_issue` | `fallback` | `none` | No deterministic rule matched normalized text 'checkout showed green tick then refreshed back to unpaid screen'; offline fallback scored provisional evidence [none] toward 'login_issue' (confidence=0.15, needs_human_review=True) instead of 'payment_failed'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'payment_failed' matching 'checkout showed green tick then refreshed back to unpaid screen', or route to Gemini fallback. |
| `FH_12` | `refund_request` | `price_question` | `fallback` | `none` | No deterministic rule matched normalized text 'revert fee'; offline fallback scored provisional evidence [pricing:price_fee] toward 'price_question' (confidence=0.44, needs_human_review=True) instead of 'refund_request'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'refund_request' matching 'revert fee', or route to Gemini fallback. |
| `FH_13` | `refund_request` | `price_question` | `fallback` | `none` | No deterministic rule matched normalized text '1499 pay ho gaya double bar, ek payment ka paisa return karo'; offline fallback scored provisional evidence [payment:payment_word, pricing:price_fee] toward 'price_question' (confidence=0.44, needs_human_review=True) instead of 'refund_request'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'refund_request' matching '1499 pay ho gaya double bar, ek payment ka paisa return karo', or route to Gemini fallback. |
| `FH_14` | `refund_request` | `login_issue` | `fallback` | `none` | No deterministic rule matched normalized text 'i accidentally enrolled twice on the same email, need one reversed'; offline fallback scored provisional evidence [none] toward 'login_issue' (confidence=0.15, needs_human_review=True) instead of 'refund_request'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'refund_request' matching 'i accidentally enrolled twice on the same email, need one reversed', or route to Gemini fallback. |
| `FH_16` | `certificate_not_received` | `login_issue` | `fallback` | `none` | No deterministic rule matched normalized text 'fnal exm pass kia kal pr certfkte mail pr nahi mila'; offline fallback scored provisional evidence [none] toward 'login_issue' (confidence=0.15, needs_human_review=True) instead of 'certificate_not_received'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'certificate_not_received' matching 'fnal exm pass kia kal pr certfkte mail pr nahi mila', or route to Gemini fallback. |
| `FH_19` | `certificate_not_received` | `login_issue` | `fallback` | `none` | No deterministic rule matched normalized text 'naam galat'; offline fallback scored provisional evidence [none] toward 'login_issue' (confidence=0.15, needs_human_review=True) instead of 'certificate_not_received'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'certificate_not_received' matching 'naam galat', or route to Gemini fallback. |
| `FH_21` | `certificate_not_received` | `price_question` | `fallback` | `none` | No deterministic rule matched normalized text 'portal pe badge dikh raha hai par downloadable doc kahan milega?'; offline fallback scored provisional evidence [none] toward 'price_question' (confidence=0.15, needs_human_review=True) instead of 'certificate_not_received'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'certificate_not_received' matching 'portal pe badge dikh raha hai par downloadable doc kahan milega?', or route to Gemini fallback. |
| `FH_22` | `login_issue` | `price_question` | `fallback` | `none` | No deterministic rule matched normalized text 'entering the verification code throws a session expired error'; offline fallback scored provisional evidence [pricing:discount] toward 'price_question' (confidence=0.44, needs_human_review=True) instead of 'login_issue'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'login_issue' matching 'entering the verification code throws a session expired error', or route to Gemini fallback. |
| `FH_26` | `login_issue` | `course_access` | `fallback` | `none` | No deterministic rule matched normalized text 'locked out'; offline fallback scored provisional evidence [course:locked] toward 'course_access' (confidence=0.44, needs_human_review=True) instead of 'login_issue'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'login_issue' matching 'locked out', or route to Gemini fallback. |
| `FH_27` | `login_issue` | `price_question` | `rules` | `pricing_discounts_and_emi` | Deterministic rule(s) [pricing_discounts_and_emi] matched normalized text 'installment ke bajay pure 249 diye phir bhi account sign in block hai' (evidence: pricing:price_fee|emi_installment) and fired 'price_question' ahead of 'login_issue'-specific patterns. | For the next classifier version (post-holdout freeze), add negative_patterns or tighten priority on [pricing_discounts_and_emi] and add a pattern for 'login_issue' covering 'installment ke bajay pure 249 diye phir bhi account sign in block hai'. |
| `FH_28` | `login_issue` | `course_access` | `fallback` | `none` | No deterministic rule matched normalized text 'switched phones yesterday and app keeps spinning on welcome screen'; offline fallback scored provisional evidence [course:course_module] toward 'course_access' (confidence=0.44, needs_human_review=True) instead of 'login_issue'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'login_issue' matching 'switched phones yesterday and app keeps spinning on welcome screen', or route to Gemini fallback. |
| `FH_33` | `course_access` | `login_issue` | `fallback` | `none` | No deterministic rule matched normalized text 'blank player'; offline fallback scored provisional evidence [none] toward 'login_issue' (confidence=0.15, needs_human_review=True) instead of 'course_access'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'course_access' matching 'blank player', or route to Gemini fallback. |
| `FH_35` | `course_access` | `login_issue` | `fallback` | `none` | No deterministic rule matched normalized text 'purchased yesterday and now only preview clips appear in library'; offline fallback scored provisional evidence [none] toward 'login_issue' (confidence=0.15, needs_human_review=True) instead of 'course_access'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'course_access' matching 'purchased yesterday and now only preview clips appear in library', or route to Gemini fallback. |
| `FH_38` | `price_question` | `payment_failed` | `fallback` | `none` | No deterministic rule matched normalized text 'do you accept part payments without using a credit card?'; offline fallback scored provisional evidence [payment:upi_gateway] toward 'payment_failed' (confidence=0.44, needs_human_review=True) instead of 'price_question'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'price_question' matching 'do you accept part payments without using a credit card?', or route to Gemini fallback. |
| `FH_40` | `price_question` | `course_access` | `fallback` | `none` | No deterministic rule matched normalized text 'course tariff?'; offline fallback scored provisional evidence [course:course_module] toward 'course_access' (confidence=0.44, needs_human_review=True) instead of 'price_question'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'price_question' matching 'course tariff?', or route to Gemini fallback. |
| `FH_41` | `price_question` | `certificate_not_received` | `fallback` | `none` | No deterministic rule matched normalized text 'kya 249 wale spoken english me bhi certificate free milta hai?'; offline fallback scored provisional evidence [certificate:certificate, pricing:price_fee] toward 'certificate_not_received' (confidence=0.31, needs_human_review=True) instead of 'price_question'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'price_question' matching 'kya 249 wale spoken english me bhi certificate free milta hai?', or route to Gemini fallback. |
| `FH_43` | `job_guarantee_question` | `price_question` | `fallback` | `none` | No deterministic rule matched normalized text 'what percentage of learners land interviews after completing this track?'; offline fallback scored provisional evidence [none] toward 'price_question' (confidence=0.15, needs_human_review=True) instead of 'job_guarantee_question'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'job_guarantee_question' matching 'what percentage of learners land interviews after completing this track?', or route to Gemini fallback. |
| `FH_44` | `job_guarantee_question` | `login_issue` | `fallback` | `none` | No deterministic rule matched normalized text 'cource khtm hone pe kmpni me intrvw lgwate ho kya'; offline fallback scored provisional evidence [none] toward 'login_issue' (confidence=0.15, needs_human_review=True) instead of 'job_guarantee_question'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'job_guarantee_question' matching 'cource khtm hone pe kmpni me intrvw lgwate ho kya', or route to Gemini fallback. |
| `FH_46` | `job_guarantee_question` | `price_question` | `fallback` | `none` | No deterministic rule matched normalized text 'placmnt assrnce?'; offline fallback scored provisional evidence [none] toward 'price_question' (confidence=0.15, needs_human_review=True) instead of 'job_guarantee_question'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'job_guarantee_question' matching 'placmnt assrnce?', or route to Gemini fallback. |
| `FH_47` | `job_guarantee_question` | `price_question` | `fallback` | `none` | No deterministic rule matched normalized text 'hiring partners?'; offline fallback scored provisional evidence [none] toward 'price_question' (confidence=0.15, needs_human_review=True) instead of 'job_guarantee_question'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'job_guarantee_question' matching 'hiring partners?', or route to Gemini fallback. |
| `FH_49` | `job_guarantee_question` | `price_question` | `fallback` | `none` | No deterministic rule matched normalized text 'do recruiters actually value this credential for entry-level roles?'; offline fallback scored provisional evidence [none] toward 'price_question' (confidence=0.15, needs_human_review=True) instead of 'job_guarantee_question'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'job_guarantee_question' matching 'do recruiters actually value this credential for entry-level roles?', or route to Gemini fallback. |
| `FH_50` | `stop_messages` | `login_issue` | `fallback` | `none` | No deterministic rule matched normalized text 'please mute my contact from marketing reminders permanently'; offline fallback scored provisional evidence [none] toward 'login_issue' (confidence=0.15, needs_human_review=True) instead of 'stop_messages'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'stop_messages' matching 'please mute my contact from marketing reminders permanently', or route to Gemini fallback. |
| `FH_51` | `stop_messages` | `login_issue` | `fallback` | `none` | No deterministic rule matched normalized text 'whtsapp pr br br message bhejna bnd karo'; offline fallback scored provisional evidence [none] toward 'login_issue' (confidence=0.15, needs_human_review=True) instead of 'stop_messages'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'stop_messages' matching 'whtsapp pr br br message bhejna bnd karo', or route to Gemini fallback. |
| `FH_52` | `stop_messages` | `login_issue` | `fallback` | `none` | No deterministic rule matched normalized text 'dont alert me with promotional pings anymore'; offline fallback scored provisional evidence [none] toward 'login_issue' (confidence=0.15, needs_human_review=True) instead of 'stop_messages'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'stop_messages' matching 'dont alert me with promotional pings anymore', or route to Gemini fallback. |
| `FH_53` | `stop_messages` | `login_issue` | `fallback` | `none` | No deterministic rule matched normalized text 'no promo messages'; offline fallback scored provisional evidence [none] toward 'login_issue' (confidence=0.15, needs_human_review=True) instead of 'stop_messages'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'stop_messages' matching 'no promo messages', or route to Gemini fallback. |
| `FH_54` | `stop_messages` | `login_issue` | `fallback` | `none` | No deterministic rule matched normalized text 'opt out'; offline fallback scored provisional evidence [none] toward 'login_issue' (confidence=0.15, needs_human_review=True) instead of 'stop_messages'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'stop_messages' matching 'opt out', or route to Gemini fallback. |
| `FH_55` | `stop_messages` | `refund_request` | `rules` | `refund_general` | Deterministic rule(s) [refund_general] matched normalized text 'maine refund le liya hai ab course offers bhejna band karo' (evidence: course:course_module, refund:refund, opt_out:mat_bhejo) and fired 'refund_request' ahead of 'stop_messages'-specific patterns. | For the next classifier version (post-holdout freeze), add negative_patterns or tighten priority on [refund_general] and add a pattern for 'stop_messages' covering 'maine refund le liya hai ab course offers bhejna band karo'. |
| `FH_56` | `stop_messages` | `login_issue` | `fallback` | `none` | No deterministic rule matched normalized text 'kindly take this mobile number off your campaign list'; offline fallback scored provisional evidence [none] toward 'login_issue' (confidence=0.15, needs_human_review=True) instead of 'stop_messages'. | For the next classifier version (post-holdout freeze), add conservative normalization aliases and a deterministic rule for 'stop_messages' matching 'kindly take this mobile number off your campaign list', or route to Gemini fallback. |

## 7. Fallback & Human-Review Queue

| Message ID | Language | Difficulty | True Intent | Predicted | Source | Human Review | Message |
|---|---|---|---|---|---|---|---|
| `FH_01` | `english` | `standard` | `payment_failed` | `payment_failed` | `fallback` | `True` | UPI gateway timed out after OTP verification and balance dropped by Rs 249 |
| `FH_02` | `hinglish` | `spelling_variation` | `payment_failed` | `course_access` | `fallback` | `True` | pytm se pese kategye par dashboard abhi bhi locked bata rha h |
| `FH_03` | `english` | `negation` | `payment_failed` | `price_question` | `fallback` | `True` | receipt never generated even though bank SMS confirms Rs 1,499 debit |
| `FH_05` | `hinglish` | `short` | `payment_failed` | `login_issue` | `fallback` | `True` | paisa fasa |
| `FH_06` | `hinglish` | `overlapping_intent` | `payment_failed` | `course_access` | `fallback` | `True` | course kholne jata hu toh checkout dubara khul jata hai jabki pay kar chuka |
| `FH_07` | `english` | `ambiguous` | `payment_failed` | `login_issue` | `fallback` | `True` | checkout showed green tick then refreshed back to unpaid screen |
| `FH_12` | `english` | `short` | `refund_request` | `price_question` | `fallback` | `True` | revert fee |
| `FH_13` | `hinglish` | `overlapping_intent` | `refund_request` | `price_question` | `fallback` | `True` | 1499 pay ho gya double bar, ek payment ka paisa return karo |
| `FH_14` | `english` | `ambiguous` | `refund_request` | `login_issue` | `fallback` | `True` | I accidentally enrolled twice on the same email, need one reversed |
| `FH_15` | `english` | `standard` | `certificate_not_received` | `certificate_not_received` | `fallback` | `True` | two days since my final assessment score updated and certificate hasn't arrived |
| `FH_16` | `hinglish` | `spelling_variation` | `certificate_not_received` | `login_issue` | `fallback` | `True` | fnal exm pass kia kal pr certfkte mail pr nhi mila |
| `FH_17` | `english` | `negation` | `certificate_not_received` | `certificate_not_received` | `fallback` | `True` | my surname has a typo on the generated certificate, need a fix |
| `FH_19` | `hinglish` | `short` | `certificate_not_received` | `login_issue` | `fallback` | `True` | naam galat |
| `FH_20` | `english` | `overlapping_intent` | `certificate_not_received` | `certificate_not_received` | `fallback` | `True` | finished all lectures and paid full Rs 249 fee, how do I get my completion PDF? |
| `FH_21` | `hinglish` | `ambiguous` | `certificate_not_received` | `price_question` | `fallback` | `True` | portal pe badge dikh raha hai par downloadable doc kahan milega? |
| `FH_22` | `english` | `standard` | `login_issue` | `price_question` | `fallback` | `True` | entering the verification code throws a session expired error |
| `FH_23` | `hinglish` | `spelling_variation` | `login_issue` | `login_issue` | `fallback` | `True` | paswrd rset link open nhi hora, login faled aa rha |
| `FH_24` | `english` | `negation` | `login_issue` | `login_issue` | `fallback` | `True` | two-factor SMS is not coming to my registered SIM |
| `FH_25` | `hinglish` | `abbreviation` | `login_issue` | `login_issue` | `fallback` | `True` | id pass glt bta rha |
| `FH_26` | `english` | `short` | `login_issue` | `course_access` | `fallback` | `True` | locked out |
| `FH_27` | `hinglish` | `overlapping_intent` | `login_issue` | `price_question` | `rules` | `False` | installment ke bajay pure 249 diye phir bhi account sign in block hai |
| `FH_28` | `english` | `ambiguous` | `login_issue` | `course_access` | `fallback` | `True` | switched phones yesterday and app keeps spinning on welcome screen |
| `FH_29` | `english` | `standard` | `course_access` | `course_access` | `fallback` | `True` | chapter 5 stream freezes after thirty seconds on WiFi |
| `FH_30` | `hinglish` | `spelling_variation` | `course_access` | `course_access` | `fallback` | `True` | modle 4 ki rcording chal nhi rhi, black scrn aa rhi |
| `FH_31` | `english` | `negation` | `course_access` | `course_access` | `fallback` | `True` | the practice dataset link inside SQL module doesn't download |
| `FH_32` | `hinglish` | `abbreviation` | `course_access` | `course_access` | `fallback` | `True` | vid aur audio sync nhi h |
| `FH_33` | `english` | `short` | `course_access` | `login_issue` | `fallback` | `True` | blank player |
| `FH_34` | `hinglish` | `overlapping_intent` | `course_access` | `course_access` | `fallback` | `True` | fee verify ho chuki hai, phir bhi Data Analytics Pro ka week 1 lock dikh raha |
| `FH_35` | `english` | `ambiguous` | `course_access` | `login_issue` | `fallback` | `True` | purchased yesterday and now only preview clips appear in library |
| `FH_36` | `english` | `standard` | `price_question` | `price_question` | `fallback` | `True` | is the Rs 249 charge one-time or recurring monthly? |
| `FH_37` | `hinglish` | `spelling_variation` | `price_question` | `price_question` | `fallback` | `True` | data analyitcs pro ki fess 1499 h ya alag gst lgega? |
| `FH_38` | `english` | `negation` | `price_question` | `payment_failed` | `fallback` | `True` | do you accept part payments without using a credit card? |
| `FH_39` | `hinglish` | `abbreviation` | `price_question` | `price_question` | `fallback` | `True` | discnt milega kya? |
| `FH_40` | `english` | `short` | `price_question` | `course_access` | `fallback` | `True` | course tariff? |
| `FH_41` | `hinglish` | `overlapping_intent` | `price_question` | `certificate_not_received` | `fallback` | `True` | kya 249 wale spoken english me bhi certificate free milta h? |
| `FH_42` | `english` | `ambiguous` | `price_question` | `price_question` | `fallback` | `True` | compare the Rs 249 bundle versus Data Analytics Pro pricing |
| `FH_43` | `english` | `standard` | `job_guarantee_question` | `price_question` | `fallback` | `True` | what percentage of learners land interviews after completing this track? |
| `FH_44` | `hinglish` | `spelling_variation` | `job_guarantee_question` | `login_issue` | `fallback` | `True` | cource khtm hone pe kmpni me intrvw lgwate ho kya |
| `FH_45` | `english` | `negation` | `job_guarantee_question` | `job_guarantee_question` | `fallback` | `True` | you won't assure a job contract, right, only skill prep? |
| `FH_46` | `hinglish` | `abbreviation` | `job_guarantee_question` | `price_question` | `fallback` | `True` | placmnt assrnce? |
| `FH_47` | `english` | `short` | `job_guarantee_question` | `price_question` | `fallback` | `True` | hiring partners? |
| `FH_49` | `english` | `ambiguous` | `job_guarantee_question` | `price_question` | `fallback` | `True` | do recruiters actually value this credential for entry-level roles? |
| `FH_50` | `english` | `standard` | `stop_messages` | `login_issue` | `fallback` | `True` | please mute my contact from marketing reminders permanently |
| `FH_51` | `hinglish` | `spelling_variation` | `stop_messages` | `login_issue` | `fallback` | `True` | whtsapp pr br br msg bhejna bnd kro |
| `FH_52` | `english` | `negation` | `stop_messages` | `login_issue` | `fallback` | `True` | don't alert me with promotional pings anymore |
| `FH_53` | `hinglish` | `abbreviation` | `stop_messages` | `login_issue` | `fallback` | `True` | no promo msgs |
| `FH_54` | `english` | `short` | `stop_messages` | `login_issue` | `fallback` | `True` | opt out |
| `FH_55` | `hinglish` | `overlapping_intent` | `stop_messages` | `refund_request` | `rules` | `False` | maine refund le liya hai ab course offers bhejna band karo |
| `FH_56` | `english` | `ambiguous` | `stop_messages` | `login_issue` | `fallback` | `True` | kindly take this mobile number off your campaign list |

## 8. Limitations & Recommendations

- **Small internal sample (56 examples)**: Designed to stress-test English, Hinglish, abbreviations, typos, negation, short fragments, and overlapping contexts; not a statistically representative sample of Beep's production traffic and **not official Beep labels**.
- **Offline deterministic mode**: Evaluation ran without live Gemini API calls (`ai_classifier=None`), so messages outside deterministic regex rules trigger `source="fallback"` and `needs_human_review=True`.
- **Human review recommendation**: Any message returning `needs_human_review=True` (`source="fallback"`) when Gemini is unavailable should be routed to Gemini AI fallback or a human support agent rather than relying solely on heuristic fallback.
