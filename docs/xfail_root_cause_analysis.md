# XFAIL Root Cause Analysis – 14 Holdout Diagnostic Cases

This document records the investigation of all `14` expected-failure (`XFAIL`) cases from `HOLDOUT_EVAL_DATASET` (`frozen-v2.0-rules-hybrid`) before implementing any generalizable fixes.

> **Evaluation Integrity Note**: Because these 14 cases were inspected to diagnose failure mechanisms and inform classifier repairs, the original 40-example `HO_01`–`HO_40` set is now reclassified as a **Diagnostic / Regression Dataset** (`DIAGNOSTIC_HOLDOUT_DATASET`), never as an untouched blind benchmark. A separate, newly authored **56-example Independent Holdout Benchmark (`FH_01`–`FH_56`)** was created strictly independently and evaluated **only after** freezing the upgraded classifier (`v3.0-rules-hybrid`).

---

## 1. Exact Baseline Inspection Table (Pre-Fix State)

| ID | Message Text | True Label | Pred Label | Source & Conf | Matched Rules | Evidence Extracted | Primary Root Cause Category |
|---|---|---|---|---|---|---|---|
| `HO_03` | `money left my bank account but course did not activate` | `payment_failed` | `course_access` | `fallback` (`0.44`, `calibrated_evidence`) | `()` | `('course:course_module',)` | Weak intent evidence + Negation handling |
| `HO_05` | `fee pay ki 2 ghante pehle, abhi bhi pay now button dikha raha hai` | `payment_failed` | `price_question` | `fallback` (`0.44`, `calibrated_evidence`) | `()` | `('pricing:price_fee',)` | Missing Hinglish vocabulary + Intent overlap |
| `HO_07` | `glti se 2 bar buy ho gya, 1 ka rfnd bhej do pls` | `refund_request` | `login_issue` | `fallback` (`0.15`, `uncalibrated_structural_cue`) | `()` | `()` | Spelling variation / abbreviation + Missing Hinglish vocabulary |
| `HO_08` | `ye course mere kaam ka nahi h, paise lauta do` | `refund_request` | `course_access` | `fallback` (`0.44`, `calibrated_evidence`) | `()` | `('course:course_module',)` | Missing Hinglish vocabulary + Negation handling |
| `HO_10` | `my payment went through for the wrong batch, can I get it reversed?` | `refund_request` | `payment_failed` | `fallback` (`0.44`, `calibrated_evidence`) | `()` | `('payment:payment_word',)` | Intent overlap + Weak intent evidence |
| `HO_14` | `no cert` | `certificate_not_received` | `login_issue` | `fallback` (`0.15`, `uncalibrated_structural_cue`) | `()` | `()` | Spelling variation (abbreviation) + Negation handling |
| `HO_20` | `course kharidne ke baad id block dikha rha hai` | `login_issue` | `course_access` | `fallback` (`0.44`, `calibrated_evidence`) | `()` | `('course:course_module',)` | Missing Hinglish vocabulary + Intent overlap |
| `HO_21` | `the PDF notes inside week 2 won't open on Android` | `course_access` | `certificate_not_received` | `fallback` (`0.44`, `calibrated_evidence`) | `()` | `('certificate:download_pdf',)` | Weak intent evidence + Normalization + Intent overlap |
| `HO_25` | `can someone unlock the bonus lessons? I already cleared the payment last night` | `course_access` | `payment_failed` | `fallback` (`0.44`, `calibrated_evidence`) | `()` | `('payment:payment_word',)` | Intent overlap + Weak intent evidence |
| `HO_32` | `placemnt ka kya scene h, salary packge kitna milta h?` | `job_guarantee_question` | `price_question` | `fallback` (`0.15`, `uncalibrated_structural_cue`) | `()` | `()` | Spelling variation + Missing Hinglish vocabulary |
| `HO_33` | `if I don't get shortlisted after finishing, do you still refer students?` | `job_guarantee_question` | `price_question` | `fallback` (`0.15`, `uncalibrated_structural_cue`) | `()` | `()` | Weak intent evidence + Negation handling |
| `HO_35` | `certificate lene ke baad Naukri lagne ke kitne chances hain?` | `job_guarantee_question` | `certificate_not_received` | `fallback` (`0.31`, `calibrated_tie`) | `()` | `('certificate:certificate', 'career:job_placement')` | Missing Hinglish vocabulary + Intent overlap + Tie precedence |
| `HO_36` | `please remove me from your promotional broadcast list` | `stop_messages` | `login_issue` | `fallback` (`0.15`, `uncalibrated_structural_cue`) | `()` | `()` | Weak intent evidence |
| `HO_37` | `msg mt bhejo yr, roz roz notification aata h` | `stop_messages` | `login_issue` | `fallback` (`0.15`, `uncalibrated_structural_cue`) | `()` | `()` | Missing Hinglish vocabulary (shorthand `mt`) + Weak intent evidence |

---

## 2. Detailed Case-by-Case Diagnosis & Generalizable Fix Strategy

Notice an important systemic strength verified in Step 1: **none** of the 14 errors came from an overconfident wrong deterministic rule (`matched_rules=()` across all 14 cases, `needs_human_review=True` on all 14). Every error arose because normalization aliases, phrase-level contextual rules, or disambiguating evidence missed legitimate bilingual expressions:

1. **`HO_03` (`payment_failed`)**: `payment_failed_and_deducted` recognized bank deduction via `(debited|deducted|kat gaya|cut)` + missing access, but missed idiomatic debit phrasing (`"money left my bank account"`) paired with activation negation (`"did not activate"`).  
   - **Fix**: Generalize `payment_failed_and_deducted` and `payment` clues to capture `(money|amount) left ... bank account` and non-activation phrases `(did not|didnt|not) activate` while preserving negative exclusions for post-payment unlock requests.

2. **`HO_05` (`payment_failed`)**: `"fee pay ki 2 ghante pehle, abhi bhi pay now button dikha raha hai"` describes paying a fee (`fee pay ki`) while checkout still displays `"pay now"`. Because only `"fee"` was recognized, pricing evidence won fallback.  
   - **Fix**: Add payment-settled + still-showing-pay-prompt contextual pattern (`(fee|fees|payment) pay ki ... (abhi bhi|still) ... pay now`) to `payment_failed_and_deducted` and suppress competing `pricing` penalty when payment-already-made context is present.

3. **`HO_07` (`refund_request`)**: `"glti se 2 bar buy ho gya, 1 ka rfnd bhej do pls"` retained `"glti"` (`galti`) and `"rfnd"` (`refund`) unnormalized, leaving zero clues (`uncalibrated_structural_cue` `login_issue`).  
   - **Fix**: Add conservative word-boundary aliases `glti -> galti`, `rfnd -> refund`, `bar -> baar` (or duplicate-purchase pattern `(?:2|do)\s+baar?\s+(?:buy|purchase)` in `refund_explicit`—wait: `"bar"` alone can be English `"bar"`, so keep `"bar"` ONLY inside contextual `\b2\s+bar\s+(?:buy|paid|deducted|purchase)\b` rather than rewriting `"bar"` globally!).

4. **`HO_08` (`refund_request`)**: `"ye course mere kaam ka nahi h, paise lauta do"` expresses dissatisfaction with negation (`"kaam ka nahi"`) plus colloquial refund ask (`"paise lauta do"`).  
   - **Fix**: Add Hindi return-money phrasing `paise?\s+(?:lauta|wapas)\s+(?:do|karo|chahiye|milega)` and `(?:mere\s+)?kaam\s+ka\s+nahi` to `refund_explicit` and `refund` evidence clues (without suppressing real `course_access` issues when `"lauta"`/`"refund"` is absent).

5. **`HO_10` (`refund_request`)**: `"my payment went through for the wrong batch, can I get it reversed?"` contains `"payment"`, causing fallback to pick `payment_failed`, even though wrong-batch purchase reversal is an explicit `refund_request`.  
   - **Fix**: Add `wrong\s+(?:batch|course|plan)` and `(?:get\s+it|payment)\s+reversed|reverse\s+(?:my\s+)?payment` to `refund_explicit` (which sits ahead of `payment_failed_and_deducted` in `_RULES`).

6. **`HO_14` (`certificate_not_received`)**: `"no cert"` uses standard domain shorthand `"cert"` paired with negation `"no"`.  
   - **Fix**: Add conservative alias `cert -> certificate` and extend short/explicit certificate rules to recognize `\bno\s+certificate\b` (`certificate_delivery_and_download` / `_SHORT_SINGLE_INTENT_PATTERNS`) with negative exclusion preventing false positives on job/pricing sentences.

7. **`HO_20` (`login_issue`)**: `"course kharidne ke baad id block dikha rha hai"` overlaps `course` (`course_module` clue) with authentication failure (`id block`).  
   - **Fix**: Add `\b(?:id|account|user)\s+(?:block(?:ed)?|disable[d]?|suspend(?:ed)?)\b` to `login_and_auth_issues` and `auth` clues, keeping `login_and_auth_issues` ahead of `course_and_content_access` (and adding `id block` exclusion to course access fallback scoring).

8. **`HO_21` (`course_access`)**: `"the PDF notes inside week 2 won't open on Android"` had two issues: `won't` was not normalized to `wont`, and `"pdf"` unconditionally incremented `[certificate:download_pdf]` clues even for study `"pdf notes"`.  
   - **Fix**: Normalize `won['’]t -> wont` in `_CONTEXTUAL_REPLACEMENTS`; match study material access failures (`\b(?:pdf\s+notes?|notes|slides?|workbook|material)\b.*\b(?:wont|will\s+not|not|nahi)\s+(?:open|opening|load|loading|download)\b` and `week\s*\d+.*\b(?:wont|not)\s+open`) in `course_and_content_access`; tighten `[certificate:download_pdf]` so `"pdf notes"` / `"notes pdf"` does not masquerade as a missing certificate.

9. **`HO_25` (`course_access`)**: `"can someone unlock the bonus lessons? I already cleared the payment last night"` mentions `"cleared the payment"`, causing fallback `payment_failed`, when the intent is unlocking course lessons (`course_access`).  
   - **Fix**: Add `unlock\s+(?:the\s+)?(?:bonus\s+)?(?:lessons?|modules?|chapters?|course)` to `course_and_content_access`, and recognize `cleared\s+(?:the\s+)?payment` / `already\s+(?:paid|cleared)` under `even_after_payment`-style negative exclusion for `payment_failed` so settled payments never override locked-content requests.

10. **`HO_32` (`job_guarantee_question`)**: `"placemnt ka kya scene h, salary packge kitna milta h?"` failed due to typos (`placemnt`, `packge`, contextual `scene h` -> `scene hai`) and missing salary/placement inquiry patterns.  
    - **Fix**: Add typos `placemnt -> placement` and `packge -> package`, expand `kya scene hai` / `salary package` / `placement ... scene` patterns in `job_guarantee_and_placement` and `career` evidence clues.

11. **`HO_33` (`job_guarantee_question`)**: `"if I don't get shortlisted after finishing, do you still refer students?"` uses hiring/referral terminology (`shortlisted`, `refer students`) absent from rules and evidence.  
    - **Fix**: Add `\b(?:shortlist(?:ed)?|refer\s+students?|job\s+referrals?|interview\s+referrals?)\b` to `job_guarantee_and_placement` and `career` clues.

12. **`HO_35` (`job_guarantee_question`)**: `"certificate lene ke baad Naukri lagne ke kitne chances hain?"` mentions `"certificate"` before Hindi `"naukri lagne"`. `certificate_delivery_and_download` did not match, leaving a tie in fallback (`certificate:certificate` vs `career:job_placement`, both `0.25`) that resolved by `ALLOWED_INTENTS` tuple order to `certificate_not_received`.  
    - **Fix**: Add `\bnaukri\s+(?:lagne|lagti|milegi|chances?)\b` and `\bcertificate\s+lene\s+ke\s+baad\b.*\b(?:job|naukri|placement)\b` to `job_guarantee_and_placement` (which precedes `certificate_delivery_and_download` in `_RULES`), and include `\bnaukri\b` in `certificate_not_received`'s negative exclusion & evidence penalty.

13. **`HO_36` (`stop_messages`)**: `"please remove me from your promotional broadcast list"` is a direct broadcast opt-out using `"broadcast list"` rather than `"number"` or `"unsubscribe"`.  
    - **Fix**: Add `\b(?:remove|delete)\s+me\s+from\s+(?:your\s+)?(?:promotional\s+)?(?:broadcast|mailing|whatsapp|message)?\s*list\b` and `\b(?:opt\s*out|broadcast\s+list)\b` to `stop_opt_out_phrases` and `opt_out` clues.

14. **`HO_37` (`stop_messages`)**: `"msg mt bhejo yr, roz roz notification aata h"` normalized `msg -> message`, leaving `"mt"` (`mat`) and `"yr"` (`yaar`) unnormalized, and `"mat bhejo yaar"` / `"notification aata hai"` fell outside `stop_opt_out_phrases`.  
    - **Fix**: Map conservative Hinglish opt-out shorthand `mt -> mat` in contextual `\bmt\s+bhejo\b` (rather than blindly rewriting standalone `"mt"` which can mean `"empty"`/`"mount"`!), normalize `\byr\b -> yaar` in Hindi contexts or match `\bmat\s+bhejo\b` paired with opt-out message/notification context (`\b(?:message|sms|whatsapp|notification)s?\b` anywhere in message or `mat bhejo yaar`) cleanly in `stop_opt_out_phrases`.
