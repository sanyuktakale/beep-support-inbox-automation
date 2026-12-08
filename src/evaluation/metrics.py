"""Reproducible classification evaluation, confusion matrix, and reporting workflow."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.classification.ai_classifier import validate_intent
from src.classification.classifier import ClassificationDecision, ClassificationResult, HybridClassifier
from src.classification.normalization import normalize_text
from src.config.settings import ALLOWED_INTENTS, ALLOWED_INTENTS_SET, PROJECT_ROOT

DEFAULT_EVAL_OUTPUT_DIR: Path = PROJECT_ROOT / "data" / "output" / "evaluation"
CLASSIFIER_VERSION: str = "v3.0-rules-hybrid"

# Preserved 24-example smoke regression set (3 examples per intent).
MANUAL_EVAL_DATASET: tuple[tuple[str, str, str], ...] = (
    ("EVAL_01", "payment failed but money debited from my account", "payment_failed"),
    ("EVAL_02", "UPI se pay kiya, amount deducted, access nahi mila", "payment_failed"),
    ("EVAL_03", "sir paisa kat gaya but course nahi khula asap", "payment_failed"),
    ("EVAL_04", "bought by mistake yesterday, need refund", "refund_request"),
    ("EVAL_05", "refund process kya hai? 3 din pehle liya tha", "refund_request"),
    ("EVAL_06", "Pls reply Please cancel my order and return my money !!", "refund_request"),
    ("EVAL_07", "my certificate pdf never came after the final test", "certificate_not_received"),
    ("EVAL_08", "Urgent!! Test pass kiya, certificate kab milega? thanks", "certificate_not_received"),
    ("EVAL_09", "certificate download link not working", "certificate_not_received"),
    ("EVAL_10", "hello sir, otp nahi aa raha login ke liye asap", "login_issue"),
    ("EVAL_11", "forgot password, no reset email", "login_issue"),
    ("EVAL_12", "Hello sir, app me login karte hi logout ho jata hai thanks", "login_issue"),
    ("EVAL_13", "Pls reply module 3 locked even after payment? asap", "course_access"),
    ("EVAL_14", "Hi, videos are not loading !!", "course_access"),
    ("EVAL_15", "sir course khul nahi raha app me pls", "course_access"),
    ("EVAL_16", "Pls reply price kya hai spoken english ka", "price_question"),
    ("EVAL_17", "Urgent!! student discount milega?", "price_question"),
    ("EVAL_18", "Hi, EMI option hai kya 1499 wale course pe asap", "price_question"),
    ("EVAL_19", "Hi, 100% job guarantee hai na?", "job_guarantee_question"),
    ("EVAL_20", "Please help. after certificate will companies call me", "job_guarantee_question"),
    ("EVAL_21", "Bhai internship dilwaoge kya course ke baad", "job_guarantee_question"),
    ("EVAL_22", "Please help. mat bhejo message baar baar", "stop_messages"),
    ("EVAL_23", "Hello sir, STOP thanks", "stop_messages"),
    ("EVAL_24", "Bhai unsubscribe me", "stop_messages"),
)


@dataclass(frozen=True)
class EvalExample:
    """Single manually labeled internal evaluation example (ground truth only)."""

    eval_id: str
    message: str
    true_intent: str
    language_style: str
    difficulty: str
    notes: str


# Small internal evaluation set (40 examples, 5 per intent) covering English, Hinglish,
# spelling variations, short messages, overlapping intents, and ambiguous messages.
# Disclosure: These are internal manually labeled examples, NOT Beep's official labels.
INTERNAL_EVAL_DATASET: tuple[EvalExample, ...] = (
    # --- payment_failed (5) ---
    EvalExample("IE_01", "payment failed but money debited from my account", "payment_failed", "english", "standard", "Clear English payment debit failure"),
    EvalExample("IE_02", "UPI se pay kiya, amount deducted, access nahi mila", "payment_failed", "hinglish", "overlapping_intent", "Deduction + missing access must map to payment_failed"),
    EvalExample("IE_03", "paymet pending dikha rha hai, paisa kat gya", "payment_failed", "hinglish", "spelling_variation", "Misspelled payment + Hinglish shorthand"),
    EvalExample("IE_04", "payment pending", "payment_failed", "english", "short", "Two-word payment failure status"),
    EvalExample("IE_05", "I paid yesterday and still waiting for help", "payment_failed", "english", "ambiguous", "Underspecified payment issue without explicit failure/deduction words"),
    # --- refund_request (5) ---
    EvalExample("IE_06", "bought by mistake yesterday, need refund", "refund_request", "english", "standard", "Accidental purchase refund request"),
    EvalExample("IE_07", "refund chahiye please, galti se buy ho gaya", "refund_request", "hinglish", "standard", "Hinglish accidental purchase refund"),
    EvalExample("IE_08", "refnd proces kya h? 2 din phle liya tha", "refund_request", "hinglish", "spelling_variation", "Abbreviated/misspelled Hinglish refund inquiry"),
    EvalExample("IE_09", "refund?", "refund_request", "english", "short", "Single-word refund question"),
    EvalExample("IE_10", "bought yesterday, not what I expected, want my money back", "refund_request", "english", "overlapping_intent", "Money back phrasing without literal word refund"),
    # --- certificate_not_received (5) ---
    EvalExample("IE_11", "my certificate pdf never came after the final test", "certificate_not_received", "english", "standard", "Missing certificate PDF"),
    EvalExample("IE_12", "Test pass kiya, certificate kab milega?", "certificate_not_received", "hinglish", "standard", "Hinglish certificate timeline"),
    EvalExample("IE_13", "certficate download link not wrking", "certificate_not_received", "english", "spelling_variation", "Typo in certificate and working"),
    EvalExample("IE_14", "certificate?", "certificate_not_received", "english", "short", "Single-word certificate inquiry"),
    EvalExample("IE_15", "certificate pe name spelling galat hai, correction chahiye", "certificate_not_received", "hinglish", "ambiguous", "Name correction in Hinglish without explicit English phrase"),
    # --- login_issue (5) ---
    EvalExample("IE_16", "forgot password, no reset email", "login_issue", "english", "standard", "Password reset email missing"),
    EvalExample("IE_17", "app me login karte hi logout ho jata hai", "login_issue", "hinglish", "standard", "Hinglish session logout loop"),
    EvalExample("IE_18", "otp nhi aa rha logn ke liye", "login_issue", "hinglish", "spelling_variation", "Shorthand nhi/rha and typo logn"),
    EvalExample("IE_19", "otp?", "login_issue", "english", "short", "Single-word OTP problem"),
    EvalExample("IE_20", "new phone pe account khul nahi raha, user invalid bol raha", "login_issue", "hinglish", "ambiguous", "Account access phrasing overlapping login vs course_access"),
    # --- course_access (5) ---
    EvalExample("IE_21", "videos are not loading in my course", "course_access", "english", "standard", "Video playback failure"),
    EvalExample("IE_22", "module 3 locked even after payment", "course_access", "english", "overlapping_intent", "Contains word payment but is course_access"),
    EvalExample("IE_23", "vedios load nhi ho rhi lesson 2 ki", "course_access", "hinglish", "spelling_variation", "Misspelled videos + Hinglish shorthand"),
    EvalExample("IE_24", "locked", "course_access", "english", "short", "Single-word locked module complaint"),
    EvalExample("IE_25", "Sir app me kuch dikh nahi raha, problem ho raha hai", "course_access", "hinglish", "ambiguous", "Underspecified app visibility issue"),
    # --- price_question (5) ---
    EvalExample("IE_26", "price kya hai spoken english ka", "price_question", "hinglish", "standard", "Hinglish course price inquiry"),
    EvalExample("IE_27", "is there any discount code available", "price_question", "english", "standard", "Discount code inquiry"),
    EvalExample("IE_28", "studnt discunt milega kya?", "price_question", "hinglish", "spelling_variation", "Misspelled student discount"),
    EvalExample("IE_29", "price?", "price_question", "english", "short", "Single-word price question"),
    EvalExample("IE_30", "Bhai kisto me de sakte hain kya 1499?", "price_question", "hinglish", "ambiguous", "Colloquial Hindi 'kisto' (installments) instead of EMI"),
    # --- job_guarantee_question (5) ---
    EvalExample("IE_31", "do you give placement guarantee", "job_guarantee_question", "english", "standard", "Placement guarantee inquiry"),
    EvalExample("IE_32", "after certificate will companies call me", "job_guarantee_question", "english", "overlapping_intent", "Contains word certificate but asks about hiring"),
    EvalExample("IE_33", "internshp dilwaoge kya course ke bad?", "job_guarantee_question", "hinglish", "spelling_variation", "Misspelled internship and baad"),
    EvalExample("IE_34", "job guarantee?", "job_guarantee_question", "english", "short", "Two-word job guarantee question"),
    EvalExample("IE_35", "Kya milega course ke baad career me?", "job_guarantee_question", "hinglish", "ambiguous", "Broad career outcome question"),
    # --- stop_messages (5) ---
    EvalExample("IE_36", "unsubscribe me please", "stop_messages", "english", "standard", "Explicit English unsubscribe"),
    EvalExample("IE_37", "mat bhejo message baar baar", "stop_messages", "hinglish", "standard", "Hinglish opt-out request"),
    EvalExample("IE_38", "pls unsubcribe my numbr", "stop_messages", "english", "spelling_variation", "Misspelled unsubscribe and number"),
    EvalExample("IE_39", "STOP", "stop_messages", "english", "short", "Single-word STOP directive"),
    EvalExample("IE_40", "please don't ping me on whatsapp again", "stop_messages", "english", "ambiguous", "Colloquial opt-out using 'ping me' instead of 'send messages'"),
)

# Existing 40-example set preserved unchanged and designated as the Development Benchmark.
DEV_EVAL_DATASET: tuple[EvalExample, ...] = INTERNAL_EVAL_DATASET

# Diagnostic / Regression Benchmark (40 examples, HO_01-HO_40): previously authored as the v2.0
# holdout set; inspected after v2.0 freeze to diagnose all 14 XFAIL misses. Reclassified strictly as
# a diagnostic/regression set (never used as an independent blind holdout after v3.0 tuning).
DIAGNOSTIC_EVAL_DATASET: tuple[EvalExample, ...] = (
    # --- payment_failed (5) ---
    EvalExample("HO_01", "txn failed on gpay, amt debited twice", "payment_failed", "english", "abbreviation", "Abbreviated UPI transaction failure with double debit"),
    EvalExample("HO_02", "phonepe se pyment kra tha, bank se rs 249 kat gye pr receipt nhi aayi", "payment_failed", "hinglish", "spelling_variation", "Hinglish misspelled payment with bank deduction and missing receipt"),
    EvalExample("HO_03", "money left my bank account but course did not activate", "payment_failed", "english", "negation", "Payment debit paired with negation of course activation"),
    EvalExample("HO_04", "card declined", "payment_failed", "english", "short", "Two-word card payment failure"),
    EvalExample("HO_05", "fee pay ki 2 ghante pehle, abhi bhi pay now button dikha raha hai", "payment_failed", "hinglish", "overlapping_intent", "Fee already paid but pay button persists instead of access"),
    # --- refund_request (5) ---
    EvalExample("HO_06", "please cancel my enrollment and issue a full refund", "refund_request", "english", "standard", "Explicit English enrollment cancellation and full refund request"),
    EvalExample("HO_07", "glti se 2 bar buy ho gya, 1 ka rfnd bhej do pls", "refund_request", "hinglish", "abbreviation", "Hinglish double-purchase accident using abbreviations glti/rfnd/pls"),
    EvalExample("HO_08", "ye course mere kaam ka nahi h, paise lauta do", "refund_request", "hinglish", "negation", "Negation of course usefulness with Hindi money-return phrase"),
    EvalExample("HO_09", "money back", "refund_request", "english", "short", "Two-word refund demand"),
    EvalExample("HO_10", "my payment went through for the wrong batch, can I get it reversed?", "refund_request", "english", "overlapping_intent", "Mentions payment and batch, but core intent is reversing wrong purchase"),
    # --- certificate_not_received (5) ---
    EvalExample("HO_11", "I completed all quizzes last week yet my completion certificate is still missing", "certificate_not_received", "english", "standard", "Completed quizzes with missing completion certificate"),
    EvalExample("HO_12", "assgnment sbmit kr diya, certifcate kb bhejoge", "certificate_not_received", "hinglish", "spelling_variation", "Hinglish typos assgnment/certifcate asking certificate dispatch timing"),
    EvalExample("HO_13", "exam clear ho gya fir bhi portal pe certificate show nahi kr rha", "certificate_not_received", "hinglish", "negation", "Passed exam paired with negation that certificate is not showing"),
    EvalExample("HO_14", "no cert", "certificate_not_received", "english", "short", "Abbreviated two-word missing certificate message"),
    EvalExample("HO_15", "I paid the extra exam fee, where do I download my verified certificate?", "certificate_not_received", "english", "overlapping_intent", "Mentions paying fee, but asks where to download certificate"),
    # --- login_issue (5) ---
    EvalExample("HO_16", "it says invalid credentials whenever I sign in with Google", "login_issue", "english", "standard", "Explicit sign-in invalid credentials error"),
    EvalExample("HO_17", "mob no change kia h, ab purane num pr otp nhi aa rha", "login_issue", "hinglish", "abbreviation", "Mobile number change OTP issue with abbreviations mob/no/num/pr/nhi"),
    EvalExample("HO_18", "verification code never reached my email so I cannot log in", "login_issue", "english", "negation", "Negation on verification code delivery preventing sign-in"),
    EvalExample("HO_19", "signin error", "login_issue", "english", "short", "Two-word authentication failure fragment"),
    EvalExample("HO_20", "course kharidne ke baad id block dikha rha hai", "login_issue", "hinglish", "overlapping_intent", "Mentions course purchase, but symptom is blocked login ID"),
    # --- course_access (5) ---
    EvalExample("HO_21", "the PDF notes inside week 2 won't open on Android", "course_access", "english", "standard", "Course study notes inside week 2 fail to open"),
    EvalExample("HO_22", "recrded clas play nhi ho rhi, sirf buffering hoti h", "course_access", "hinglish", "spelling_variation", "Misspelled recorded class buffering playback issue in Hinglish"),
    EvalExample("HO_23", "audio stopped playing midway through lecture 4", "course_access", "english", "negation", "Playback stoppage in lecture 4 using stopped without opt-out intent"),
    EvalExample("HO_24", "video blank", "course_access", "english", "short", "Two-word broken course video playback message"),
    EvalExample("HO_25", "can someone unlock the bonus lessons? I already cleared the payment last night", "course_access", "english", "overlapping_intent", "Mentions cleared payment, asks to unlock locked bonus lessons"),
    # --- price_question (5) ---
    EvalExample("HO_26", "what is the total fee including GST for the Python track?", "price_question", "english", "standard", "Total course fee and GST breakdown question"),
    EvalExample("HO_27", "clg students k lie koi offer ya coupon h kya?", "price_question", "hinglish", "abbreviation", "Abbreviated Hinglish student offer and coupon inquiry"),
    EvalExample("HO_28", "I don't have a credit card, is there any no-cost installment plan?", "price_question", "english", "negation", "Negation of credit card inside installment pricing inquiry"),
    EvalExample("HO_29", "kitne paise?", "price_question", "hinglish", "short", "Short colloquial Hindi cost inquiry"),
    EvalExample("HO_30", "kya 1499 me live doubt classes aur job portal access dono included hain?", "price_question", "hinglish", "overlapping_intent", "Mentions job portal, asks what is included in the 1499 price"),
    # --- job_guarantee_question (5) ---
    EvalExample("HO_31", "do you provide placement assistance or mock interviews for freshers?", "job_guarantee_question", "english", "standard", "Placement support and mock interview inquiry"),
    EvalExample("HO_32", "placemnt ka kya scene h, salary packge kitna milta h?", "job_guarantee_question", "hinglish", "spelling_variation", "Hinglish placement and salary package question with typos"),
    EvalExample("HO_33", "if I don't get shortlisted after finishing, do you still refer students?", "job_guarantee_question", "english", "negation", "Conditional negation asking about post-course job referrals"),
    EvalExample("HO_34", "guaranteed job?", "job_guarantee_question", "english", "short", "Two-word job guarantee question"),
    EvalExample("HO_35", "certificate lene ke baad Naukri lagne ke kitne chances hain?", "job_guarantee_question", "hinglish", "overlapping_intent", "Mentions certificate, asks about chances of getting hired"),
    # --- stop_messages (5) ---
    EvalExample("HO_36", "please remove me from your promotional broadcast list", "stop_messages", "english", "standard", "Explicit broadcast list opt-out request"),
    EvalExample("HO_37", "msg mt bhejo yr, roz roz notification aata h", "stop_messages", "hinglish", "abbreviation", "Hinglish abbreviated opt-out request msg/mt/yr/h"),
    EvalExample("HO_38", "I am no longer interested, do not text me again", "stop_messages", "english", "negation", "Negative opt-out instruction to stop texting"),
    EvalExample("HO_39", "band karo", "stop_messages", "hinglish", "short", "Two-word Hindi stop messaging command"),
    EvalExample("HO_40", "already bought the course from another number, please stop sending reminder offers", "stop_messages", "english", "overlapping_intent", "Mentions course purchase, primary request is stopping reminder offers"),
)

# Backward-compatible alias pointing to the reclassified 40-example diagnostic/regression set.
HOLDOUT_EVAL_DATASET: tuple[EvalExample, ...] = DIAGNOSTIC_EVAL_DATASET

# Fresh Independent Holdout Benchmark (56 examples, 7 per intent, FH_01-FH_56) authored separately
# and evaluated ONLY after freezing v3.0-rules-hybrid. Never used for rule tuning; NOT Beep official labels.
FRESH_HOLDOUT_EVAL_DATASET: tuple[EvalExample, ...] = (
    # --- payment_failed (7) ---
    EvalExample("FH_01", "UPI gateway timed out after OTP verification and balance dropped by Rs 249", "payment_failed", "english", "standard", "Gateway timeout + balance deduction during payment"),
    EvalExample("FH_02", "pytm se pese kategye par dashboard abhi bhi locked bata rha h", "payment_failed", "hinglish", "spelling_variation", "Paytm misspelled + money cut while dashboard stays locked"),
    EvalExample("FH_03", "receipt never generated even though bank SMS confirms Rs 1,499 debit", "payment_failed", "english", "negation", "Negation on receipt generation despite confirmed bank debit"),
    EvalExample("FH_04", "netbnk txn unsuccessful, amt debited", "payment_failed", "english", "abbreviation", "Abbreviated netbanking transaction failure with debit"),
    EvalExample("FH_05", "paisa fasa", "payment_failed", "hinglish", "short", "Two-word Hindi stuck-payment message"),
    EvalExample("FH_06", "course kholne jata hu toh checkout dubara khul jata hai jabki pay kar chuka", "payment_failed", "hinglish", "overlapping_intent", "Attempts to open course but checkout asks to pay again despite prior payment"),
    EvalExample("FH_07", "checkout showed green tick then refreshed back to unpaid screen", "payment_failed", "english", "ambiguous", "Unsettled checkout state reverting to unpaid"),
    # --- refund_request (7) ---
    EvalExample("FH_08", "want to opt for a refund since my college timings clash with live classes", "refund_request", "english", "standard", "Schedule clash refund inquiry"),
    EvalExample("FH_09", "galti se galat kors lelya, rfnd procss start krdo", "refund_request", "hinglish", "spelling_variation", "Accidental wrong course buy with misspelled Hinglish refund request"),
    EvalExample("FH_10", "haven't watched even 10% yet and it has been 2 days, please refund", "refund_request", "english", "negation", "Negation of high watch % paired with explicit 2-day refund ask"),
    EvalExample("FH_11", "pls cancel order n waps do amt", "refund_request", "hinglish", "abbreviation", "Abbreviated cancel order + return amount request"),
    EvalExample("FH_12", "revert fee", "refund_request", "english", "short", "Two-word fee reversal request"),
    EvalExample("FH_13", "1499 pay ho gya double bar, ek payment ka paisa return karo", "refund_request", "hinglish", "overlapping_intent", "Double payment occurred; asks to return excess payment"),
    EvalExample("FH_14", "I accidentally enrolled twice on the same email, need one reversed", "refund_request", "english", "ambiguous", "Accidental duplicate enrollment reversal"),
    # --- certificate_not_received (7) ---
    EvalExample("FH_15", "two days since my final assessment score updated and certificate hasn't arrived", "certificate_not_received", "english", "standard", "Delayed certificate after final assessment score"),
    EvalExample("FH_16", "fnal exm pass kia kal pr certfkte mail pr nhi mila", "certificate_not_received", "hinglish", "spelling_variation", "Misspelled final exam passed + missing certificate email"),
    EvalExample("FH_17", "my surname has a typo on the generated certificate, need a fix", "certificate_not_received", "english", "negation", "Name/surname correction request on generated certificate"),
    EvalExample("FH_18", "cert link expire dikha rha, naya bhejo", "certificate_not_received", "hinglish", "abbreviation", "Abbreviated expired certificate link replacement request"),
    EvalExample("FH_19", "naam galat", "certificate_not_received", "hinglish", "short", "Two-word Hindi name-error fragment on certificate"),
    EvalExample("FH_20", "finished all lectures and paid full Rs 249 fee, how do I get my completion PDF?", "certificate_not_received", "english", "overlapping_intent", "Mentions 249 fee and lectures, core question asks for completion PDF"),
    EvalExample("FH_21", "portal pe badge dikh raha hai par downloadable doc kahan milega?", "certificate_not_received", "hinglish", "ambiguous", "Indirect Hindi phrasing asking where downloadable certificate document is"),
    # --- login_issue (7) ---
    EvalExample("FH_22", "entering the verification code throws a session expired error", "login_issue", "english", "standard", "OTP/verification code session error"),
    EvalExample("FH_23", "paswrd rset link open nhi hora, login faled aa rha", "login_issue", "hinglish", "spelling_variation", "Misspelled password reset + login failed error"),
    EvalExample("FH_24", "two-factor SMS is not coming to my registered SIM", "login_issue", "english", "negation", "Negation on two-factor auth SMS delivery"),
    EvalExample("FH_25", "id pass glt bta rha", "login_issue", "hinglish", "abbreviation", "Abbreviated invalid ID/password message"),
    EvalExample("FH_26", "locked out", "login_issue", "english", "short", "Two-word account lockout phrase"),
    EvalExample("FH_27", "installment ke bajay pure 249 diye phir bhi account sign in block hai", "login_issue", "hinglish", "overlapping_intent", "Mentions installment and 249, symptom is blocked account sign-in"),
    EvalExample("FH_28", "switched phones yesterday and app keeps spinning on welcome screen", "login_issue", "english", "ambiguous", "Device migration login/welcome-screen hang"),
    # --- course_access (7) ---
    EvalExample("FH_29", "chapter 5 stream freezes after thirty seconds on WiFi", "course_access", "english", "standard", "Video chapter stream freezing during playback"),
    EvalExample("FH_30", "modle 4 ki rcording chal nhi rhi, black scrn aa rhi", "course_access", "hinglish", "spelling_variation", "Misspelled module recording not playing / black screen"),
    EvalExample("FH_31", "the practice dataset link inside SQL module doesn't download", "course_access", "english", "negation", "Negation on downloading course module dataset"),
    EvalExample("FH_32", "vid aur audio sync nhi h", "course_access", "hinglish", "abbreviation", "Abbreviated video/audio playback defect"),
    EvalExample("FH_33", "blank player", "course_access", "english", "short", "Two-word blank media player issue"),
    EvalExample("FH_34", "fee verify ho chuki hai, phir bhi Data Analytics Pro ka week 1 lock dikh raha", "course_access", "hinglish", "overlapping_intent", "Mentions fee verified & Data Analytics Pro, symptom is week 1 locked"),
    EvalExample("FH_35", "purchased yesterday and now only preview clips appear in library", "course_access", "english", "ambiguous", "Full purchased course missing beyond preview clips"),
    # --- price_question (7) ---
    EvalExample("FH_36", "is the Rs 249 charge one-time or recurring monthly?", "price_question", "english", "standard", "Billing structure question about Rs 249 course fee"),
    EvalExample("FH_37", "data analyitcs pro ki fess 1499 h ya alag gst lgega?", "price_question", "hinglish", "spelling_variation", "Misspelled Data Analytics Pro fees + GST question"),
    EvalExample("FH_38", "do you accept part payments without using a credit card?", "price_question", "english", "negation", "Negation of credit card inside part-payment / EMI inquiry"),
    EvalExample("FH_39", "discnt milega kya?", "price_question", "hinglish", "abbreviation", "Abbreviated Hinglish discount question"),
    EvalExample("FH_40", "course tariff?", "price_question", "english", "short", "Two-word pricing terminology inquiry"),
    EvalExample("FH_41", "kya 249 wale spoken english me bhi certificate free milta h?", "price_question", "hinglish", "overlapping_intent", "Mentions certificate, asks whether certificate is included in Rs 249 fee"),
    EvalExample("FH_42", "compare the Rs 249 bundle versus Data Analytics Pro pricing", "price_question", "english", "ambiguous", "Tiered pricing comparison inquiry"),
    # --- job_guarantee_question (7) ---
    EvalExample("FH_43", "what percentage of learners land interviews after completing this track?", "job_guarantee_question", "english", "standard", "Interview outcome rate inquiry"),
    EvalExample("FH_44", "cource khtm hone pe kmpni me intrvw lgwate ho kya", "job_guarantee_question", "hinglish", "spelling_variation", "Heavily abbreviated Hinglish company interview placement ask"),
    EvalExample("FH_45", "you won't assure a job contract, right, only skill prep?", "job_guarantee_question", "english", "negation", "Negated phrasing verifying non-guaranteed job outcomes"),
    EvalExample("FH_46", "placmnt assrnce?", "job_guarantee_question", "hinglish", "abbreviation", "Abbreviated two-word placement assurance query"),
    EvalExample("FH_47", "hiring partners?", "job_guarantee_question", "english", "short", "Two-word employer-partner inquiry"),
    EvalExample("FH_48", "1499 dene ke baad resume referral aur job support milta h kya?", "job_guarantee_question", "hinglish", "overlapping_intent", "Mentions 1499 fee, core question asks about resume referral & job support"),
    EvalExample("FH_49", "do recruiters actually value this credential for entry-level roles?", "job_guarantee_question", "english", "ambiguous", "Employer recognition and entry-level hiring value question"),
    # --- stop_messages (7) ---
    EvalExample("FH_50", "please mute my contact from marketing reminders permanently", "stop_messages", "english", "standard", "Explicit marketing reminder opt-out request"),
    EvalExample("FH_51", "whtsapp pr br br msg bhejna bnd kro", "stop_messages", "hinglish", "spelling_variation", "Misspelled WhatsApp repeated message stop command"),
    EvalExample("FH_52", "don't alert me with promotional pings anymore", "stop_messages", "english", "negation", "Negation opt-out from promotional pings"),
    EvalExample("FH_53", "no promo msgs", "stop_messages", "hinglish", "abbreviation", "Short abbreviated opt-out command"),
    EvalExample("FH_54", "opt out", "stop_messages", "english", "short", "Standard two-word unsubscribe phrase"),
    EvalExample("FH_55", "maine refund le liya hai ab course offers bhejna band karo", "stop_messages", "hinglish", "overlapping_intent", "Mentions past refund, primary command is stop sending offers"),
    EvalExample("FH_56", "kindly take this mobile number off your campaign list", "stop_messages", "english", "ambiguous", "Campaign list removal request without literal word unsubscribe"),
)


@dataclass(frozen=True)
class ClassMetrics:
    """Precision, recall, F1 score, and support for a single class."""

    label: str
    precision: float
    recall: float
    f1: float
    support: int


@dataclass(frozen=True)
class SliceMetrics:
    """Aggregated accuracy, rule coverage, and human-review rate for a slice."""

    slice_name: str
    total: int
    correct: int
    accuracy: float
    rules_covered: int
    rule_coverage_rate: float
    human_review_count: int
    human_review_rate: float


@dataclass(frozen=True)
class ErrorAnalysisRecord:
    """Structured diagnostic row for a single misclassified evaluation example."""

    benchmark: str
    message_id: str
    message: str
    language_style: str
    difficulty: str
    true_label: str
    predicted_label: str
    classification_source: str
    matched_rules: str
    needs_human_review: bool
    why_rule_failed: str
    proposed_correction: str


@dataclass(frozen=True)
class EvaluationReport:
    """Aggregated evaluation results on a labeled dataset."""

    total_examples: int
    correct_examples: int
    accuracy: float
    macro_precision: float
    macro_recall: float
    macro_f1: float
    weighted_precision: float
    weighted_recall: float
    weighted_f1: float
    labels: tuple[str, ...]
    per_class: dict[str, ClassMetrics]
    confusion_matrix: dict[str, dict[str, int]]


@dataclass(frozen=True)
class BenchmarkEvaluationResult:
    """Complete evaluation outputs for a single benchmark (development or holdout)."""

    benchmark_name: str
    dataset: tuple[EvalExample, ...]
    report: EvaluationReport
    source_counts: dict[str, int]
    rules_covered_count: int
    rule_coverage_rate: float
    human_review_count: int
    human_review_rate: float
    language_breakdown: dict[str, SliceMetrics]
    difficulty_breakdown: dict[str, SliceMetrics]
    errors: tuple[ErrorAnalysisRecord, ...]
    human_review_items: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class BilingualEvaluationSuiteArtifacts:
    """All artifacts emitted by run_bilingual_evaluation_suite."""

    dev_dataset_csv_path: Path
    holdout_dataset_csv_path: Path
    fresh_holdout_dataset_csv_path: Path
    dev_report_md_path: Path
    final_dev_report_md_path: Path
    holdout_report_md_path: Path
    xfail_resolution_report_md_path: Path
    fresh_holdout_report_md_path: Path
    error_analysis_csv_path: Path
    confusion_matrix_csv_path: Path
    dev_confusion_matrix_csv_path: Path
    holdout_confusion_matrix_csv_path: Path
    fresh_holdout_confusion_matrix_csv_path: Path
    metrics_json_path: Path
    dev_result: BenchmarkEvaluationResult
    holdout_result: BenchmarkEvaluationResult
    fresh_holdout_result: BenchmarkEvaluationResult


def evaluate_classifications(
    y_true: Sequence[str],
    y_pred: Sequence[str],
    *,
    labels: tuple[str, ...] = ALLOWED_INTENTS,
) -> EvaluationReport:
    """Compute accuracy, macro/weighted precision/recall/F1, and confusion matrix."""
    if len(y_true) != len(y_pred):
        raise ValueError(
            f"Length mismatch between y_true ({len(y_true)}) and y_pred ({len(y_pred)})"
        )
    if not y_true:
        raise ValueError("Cannot evaluate empty label sequences")

    matrix: dict[str, dict[str, int]] = {
        true_lbl: {pred_lbl: 0 for pred_lbl in labels} for true_lbl in labels
    }

    correct = 0
    for truth, pred in zip(y_true, y_pred):
        if truth not in matrix:
            raise ValueError(f"Unknown true label {truth!r}")
        if pred not in matrix[truth]:
            raise ValueError(f"Unknown predicted label {pred!r}")
        matrix[truth][pred] += 1
        if truth == pred:
            correct += 1

    per_class: dict[str, ClassMetrics] = {}
    precisions: list[float] = []
    recalls: list[float] = []
    f1_scores: list[float] = []

    total = len(y_true)
    weighted_p_sum = 0.0
    weighted_r_sum = 0.0
    weighted_f1_sum = 0.0

    for lbl in labels:
        tp = matrix[lbl][lbl]
        fp = sum(matrix[other][lbl] for other in labels if other != lbl)
        fn = sum(matrix[lbl][other] for other in labels if other != lbl)
        support = sum(matrix[lbl].values())

        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
        per_class[lbl] = ClassMetrics(
            label=lbl,
            precision=precision,
            recall=recall,
            f1=f1,
            support=support,
        )
        if support > 0:
            precisions.append(precision)
            recalls.append(recall)
            f1_scores.append(f1)
            weighted_p_sum += precision * support
            weighted_r_sum += recall * support
            weighted_f1_sum += f1 * support

    accuracy = correct / total
    macro_precision = sum(precisions) / len(precisions) if precisions else 0.0
    macro_recall = sum(recalls) / len(recalls) if recalls else 0.0
    macro_f1 = sum(f1_scores) / len(f1_scores) if f1_scores else 0.0

    return EvaluationReport(
        total_examples=total,
        correct_examples=correct,
        accuracy=accuracy,
        macro_precision=macro_precision,
        macro_recall=macro_recall,
        macro_f1=macro_f1,
        weighted_precision=weighted_p_sum / total,
        weighted_recall=weighted_r_sum / total,
        weighted_f1=weighted_f1_sum / total,
        labels=labels,
        per_class=per_class,
        confusion_matrix=matrix,
    )


def format_evaluation_report(report: EvaluationReport) -> str:
    """Format an EvaluationReport as a readable plain-text summary."""
    lines: list[str] = [
        f"Evaluated {report.total_examples} manually reviewed labeled examples:",
        f"  Exact matches: {report.correct_examples}/{report.total_examples}",
        f"  Accuracy:      {report.accuracy * 100:.2f}%",
        f"  Macro P/R/F1:  {report.macro_precision:.4f} / {report.macro_recall:.4f} / {report.macro_f1:.4f}",
        f"  Weighted F1:   {report.weighted_f1:.4f}",
        "",
        "Per-Class Metrics (Precision / Recall / F1 / Support):",
    ]
    for lbl in report.labels:
        m = report.per_class[lbl]
        lines.append(
            f"  - {lbl:25s} P={m.precision:.2f}  R={m.recall:.2f}  F1={m.f1:.2f}  n={m.support}"
        )

    lines.append("")
    lines.append("Confusion Matrix (rows=true, cols=predicted):")
    short = [lbl[:6] for lbl in report.labels]
    corner_label = "true / pred"
    lines.append("  " + f"{corner_label:25s} " + " ".join(f"{s:>6s}" for s in short))
    for lbl in report.labels:
        counts = " ".join(f"{report.confusion_matrix[lbl][col]:6d}" for col in report.labels)
        lines.append("  " + f"{lbl:25s} {counts}")

    return "\n".join(lines)


@dataclass(frozen=True)
class EvaluationArtifacts:
    """Paths and summary produced by run_evaluation_pipeline."""

    dataset_csv_path: Path
    metrics_json_path: Path
    confusion_matrix_csv_path: Path
    report_md_path: Path
    report: EvaluationReport
    source_counts: dict[str, int]
    human_review_count: int


def write_evaluation_dataset_csv(
    dataset: Sequence[EvalExample],
    output_path: Path | str,
) -> Path:
    """Write ground-truth internal evaluation examples (strictly without model predictions)."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    seen_ids: set[str] = set()

    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            ("eval_id", "message", "true_intent", "language_style", "difficulty", "notes")
        )
        for item in dataset:
            if item.eval_id in seen_ids:
                raise ValueError(f"Duplicate eval_id {item.eval_id!r} in evaluation dataset")
            seen_ids.add(item.eval_id)
            if item.true_intent not in ALLOWED_INTENTS_SET:
                raise ValueError(f"Invalid true_intent {item.true_intent!r} for {item.eval_id}")
            writer.writerow(
                (
                    item.eval_id,
                    item.message,
                    item.true_intent,
                    item.language_style,
                    item.difficulty,
                    item.notes,
                )
            )
    return path


def load_evaluation_dataset_csv(dataset_path: Path | str) -> list[EvalExample]:
    """Load ground-truth internal evaluation examples from CSV without predictions."""
    path = Path(dataset_path)
    if not path.is_file():
        raise FileNotFoundError(f"Evaluation dataset CSV not found: {path}")

    examples: list[EvalExample] = []
    seen_ids: set[str] = set()
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        expected_cols = [
            "eval_id",
            "message",
            "true_intent",
            "language_style",
            "difficulty",
            "notes",
        ]
        if reader.fieldnames != expected_cols:
            raise ValueError(
                f"Evaluation dataset must have columns {expected_cols}, found {reader.fieldnames}"
            )
        if "predicted_intent" in (reader.fieldnames or []):
            raise ValueError("Ground-truth evaluation dataset must not contain predictions")
        for row in reader:
            eid = row["eval_id"].strip()
            if not eid or eid in seen_ids:
                raise ValueError(f"Invalid or duplicate eval_id {eid!r}")
            seen_ids.add(eid)
            intent = validate_intent(row["true_intent"])
            examples.append(
                EvalExample(
                    eval_id=eid,
                    message=row["message"],
                    true_intent=intent,
                    language_style=row["language_style"],
                    difficulty=row["difficulty"],
                    notes=row["notes"],
                )
            )
    return examples


def _compute_slice_metrics(
    examples: Sequence[EvalExample],
    decisions: Sequence[ClassificationDecision],
    key_fn: Any,
) -> dict[str, SliceMetrics]:
    """Group evaluation predictions by language or difficulty slice."""
    buckets: dict[str, dict[str, int]] = {}
    for ex, dec in zip(examples, decisions):
        slice_key = str(key_fn(ex))
        stat = buckets.setdefault(
            slice_key,
            {"total": 0, "correct": 0, "rules_covered": 0, "human_review": 0},
        )
        stat["total"] += 1
        if dec.intent == ex.true_intent:
            stat["correct"] += 1
        if dec.source == "rules":
            stat["rules_covered"] += 1
        if dec.needs_human_review:
            stat["human_review"] += 1

    return {
        name: SliceMetrics(
            slice_name=name,
            total=vals["total"],
            correct=vals["correct"],
            accuracy=(vals["correct"] / vals["total"]) if vals["total"] else 0.0,
            rules_covered=vals["rules_covered"],
            rule_coverage_rate=(vals["rules_covered"] / vals["total"]) if vals["total"] else 0.0,
            human_review_count=vals["human_review"],
            human_review_rate=(vals["human_review"] / vals["total"]) if vals["total"] else 0.0,
        )
        for name, vals in buckets.items()
    }


_CURATED_ERROR_DIAGNOSTICS: dict[str, tuple[str, str]] = {
    "HO_03": (
        "payment_failed_and_deducted only matches explicit debit/kat tokens and missed 'money left my bank account' + 'did not activate', so offline fallback scored only [course:course_module].",
        "In the next rule iteration (post-freeze), add 'money left ... account' and 'did not activate' to payment deduction rules and clues.",
    ),
    "HO_05": (
        "'fee pay ki' and 'pay now button dikha raha' are missing from payment_failed_and_deducted, so fallback scored [pricing:price_fee] toward price_question.",
        "In the next rule iteration (post-freeze), match 'fee pay ki ... abhi bhi pay' / 'pay now button' under payment_failed_and_deducted.",
    ),
    "HO_07": (
        "Abbreviations 'glti' and 'rfnd' are absent from normalization.py and '2 bar buy' is not matched by refund_explicit, leaving zero clues (structural default login_issue).",
        "In the next rule iteration (post-freeze), add aliases 'rfnd'->'refund', 'glti'->'galti', and duplicate-purchase pattern '2 bar buy' to refund_explicit.",
    ),
    "HO_08": (
        "Hindi refund phrase 'paise lauta do' is missing from refund_explicit, while 'course' triggered provisional [course:course_module] fallback toward course_access.",
        "In the next rule iteration (post-freeze), add 'paise lauta do' / 'paise lauta' to refund_explicit and refund evidence clues.",
    ),
    "HO_10": (
        "'wrong batch' and 'get it reversed' are missing from refund rules, so offline fallback latched onto [payment:payment_word] and picked payment_failed.",
        "In the next rule iteration (post-freeze), add '(wrong batch|get it reversed|reverse payment)' to refund_explicit ahead of payment deduction rules.",
    ),
    "HO_14": (
        "Abbreviation 'cert' is missing from conservative normalization aliases, leaving 'no cert' with zero domain clues (defaulted to login_issue).",
        "In the next rule iteration (post-freeze), map standalone token 'cert'->'certificate' and match 'no certificate' in certificate rules.",
    ),
    "HO_20": (
        "Account state phrase 'id block' is missing from login_and_auth_issues, while 'course' caused fallback scoring toward course_access.",
        "In the next rule iteration (post-freeze), add '(id|account) (block|blocked)' to login_and_auth_issues and login clues.",
    ),
    "HO_21": (
        "Course material 'PDF notes inside week 2 won't open' lacked a course_access rule, while token 'pdf' triggered [certificate:download_pdf] provisional scoring.",
        "In the next rule iteration (post-freeze), scope 'download_pdf' clues away from 'pdf notes' and match '(pdf|notes) ... (wont|not) open' in course_and_content_access.",
    ),
    "HO_25": (
        "Phrasing 'unlock the bonus lessons' was not matched by course_and_content_access, while 'cleared the payment' triggered [payment:payment_word] provisional scoring.",
        "In the next rule iteration (post-freeze), add 'unlock ... (lessons|modules|course)' paired with 'cleared payment' to course_and_content_access.",
    ),
    "HO_32": (
        "Typos 'placemnt' and 'packge' were not normalized, leaving zero recognized clues so '?' tie-breaking defaulted to price_question.",
        "In the next rule iteration (post-freeze), map 'placemnt'->'placement' and 'packge'->'package' in normalization.py.",
    ),
    "HO_33": (
        "Placement referral phrasing ('shortlisted', 'refer students') is absent from job_guarantee_and_placement and career clues, so '?' fallback picked price_question.",
        "In the next rule iteration (post-freeze), add '(shortlisted|refer students|job referrals)' to job_guarantee_and_placement.",
    ),
    "HO_35": (
        "Hindi placement phrase 'naukri lagne' is missing from job rules, and equal evidence scores between certificate and career broke ties in favor of certificate_not_received.",
        "In the next rule iteration (post-freeze), add 'naukri (lagne|milegi|chances)' to job_guarantee_and_placement with higher precedence than certificate_issues.",
    ),
    "HO_36": (
        "Opt-out phrase 'remove me from your promotional broadcast list' lacks explicit 'unsubscribe'/'number', missing stop_opt_out_phrases and defaulting to login_issue.",
        "In the next rule iteration (post-freeze), add 'remove me from ... (broadcast|list)' to stop_opt_out_phrases.",
    ),
    "HO_37": (
        "Abbreviations 'msg' and 'mt' are not expanded in normalization.py, preventing 'mat bhejo message' from matching stop_opt_out_phrases.",
        "In the next rule iteration (post-freeze), expand conservative abbreviations 'msg'->'message' and 'mt'->'mat' in opt-out context.",
    ),
}


def _diagnose_prediction_error(
    benchmark_name: str,
    example: EvalExample,
    decision: ClassificationDecision,
) -> tuple[str, str]:
    """Generate a root-cause explanation and future fix proposal for an incorrect prediction."""
    if example.eval_id in _CURATED_ERROR_DIAGNOSTICS:
        return _CURATED_ERROR_DIAGNOSTICS[example.eval_id]

    normalized = normalize_text(example.message)
    matched = ", ".join(decision.matched_rules) if decision.matched_rules else "none"
    evidence = ", ".join(decision.evidence) if decision.evidence else "none"

    if decision.source == "rules":
        why = (
            f"Deterministic rule(s) [{matched}] matched normalized text {normalized!r} "
            f"(evidence: {evidence}) and fired {decision.intent!r} ahead of "
            f"{example.true_intent!r}-specific patterns."
        )
        proposal = (
            f"For the next classifier version (post-holdout freeze), add negative_patterns or tighten "
            f"priority on [{matched}] and add a pattern for {example.true_intent!r} covering {normalized!r}."
        )
    else:
        why = (
            f"No deterministic rule matched normalized text {normalized!r}; offline fallback scored "
            f"provisional evidence [{evidence}] toward {decision.intent!r} (confidence={decision.confidence:.2f}, "
            f"needs_human_review={decision.needs_human_review}) instead of {example.true_intent!r}."
        )
        proposal = (
            f"For the next classifier version (post-holdout freeze), add conservative normalization aliases "
            f"and a deterministic rule for {example.true_intent!r} matching {normalized!r}, or route to Gemini fallback."
        )
    return why, proposal


def evaluate_benchmark(
    benchmark_name: str,
    dataset: Sequence[EvalExample],
    *,
    classifier: HybridClassifier | None = None,
) -> BenchmarkEvaluationResult:
    """Evaluate a labeled dataset strictly with a single frozen classifier pass."""
    active_classifier = classifier or HybridClassifier(ai_classifier=None, raise_on_ai_error=False)
    dataset_tuple = tuple(dataset)

    decisions: list[ClassificationDecision] = []
    for ex in dataset_tuple:
        dec = active_classifier.classify_decision(ex.message, message_id=ex.eval_id)
        validate_intent(dec.intent)
        decisions.append(dec)

    y_true = [ex.true_intent for ex in dataset_tuple]
    y_pred = [dec.intent for dec in decisions]
    report = evaluate_classifications(y_true, y_pred)

    source_counts = dict(Counter(dec.source for dec in decisions))
    rules_covered_count = sum(1 for dec in decisions if dec.source == "rules")
    human_review_count = sum(1 for dec in decisions if dec.needs_human_review)
    total = report.total_examples

    language_breakdown = _compute_slice_metrics(
        dataset_tuple, decisions, lambda ex: ex.language_style
    )
    difficulty_breakdown = _compute_slice_metrics(
        dataset_tuple, decisions, lambda ex: ex.difficulty
    )

    errors: list[ErrorAnalysisRecord] = []
    human_review_items: list[dict[str, Any]] = []

    for ex, dec in zip(dataset_tuple, decisions):
        matched_rules_str = ";".join(dec.matched_rules) if dec.matched_rules else "none"
        if dec.intent != ex.true_intent:
            why_failed, proposed_fix = _diagnose_prediction_error(benchmark_name, ex, dec)
            errors.append(
                ErrorAnalysisRecord(
                    benchmark=benchmark_name,
                    message_id=ex.eval_id,
                    message=ex.message,
                    language_style=ex.language_style,
                    difficulty=ex.difficulty,
                    true_label=ex.true_intent,
                    predicted_label=dec.intent,
                    classification_source=dec.source,
                    matched_rules=matched_rules_str,
                    needs_human_review=dec.needs_human_review,
                    why_rule_failed=why_failed,
                    proposed_correction=proposed_fix,
                )
            )
        if dec.intent != ex.true_intent or dec.needs_human_review:
            human_review_items.append(
                {
                    "eval_id": ex.eval_id,
                    "message": ex.message,
                    "language_style": ex.language_style,
                    "difficulty": ex.difficulty,
                    "true_intent": ex.true_intent,
                    "predicted_intent": dec.intent,
                    "correct": dec.intent == ex.true_intent,
                    "source": dec.source,
                    "status": dec.status,
                    "matched_rules": matched_rules_str,
                    "needs_human_review": dec.needs_human_review,
                    "recommendation": (
                        "Route to Gemini fallback (when enabled) or human agent review due to "
                        "ambiguity / missing deterministic rule coverage."
                    ),
                }
            )

    return BenchmarkEvaluationResult(
        benchmark_name=benchmark_name,
        dataset=dataset_tuple,
        report=report,
        source_counts=source_counts,
        rules_covered_count=rules_covered_count,
        rule_coverage_rate=(rules_covered_count / total) if total else 0.0,
        human_review_count=human_review_count,
        human_review_rate=(human_review_count / total) if total else 0.0,
        language_breakdown=language_breakdown,
        difficulty_breakdown=difficulty_breakdown,
        errors=tuple(errors),
        human_review_items=tuple(human_review_items),
    )


def _write_confusion_matrix_csv(report: EvaluationReport, path: Path) -> Path:
    """Write confusion matrix CSV with rows=true_intent and columns=ALLOWED_INTENTS."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["true_intent", *ALLOWED_INTENTS])
        for true_lbl in ALLOWED_INTENTS:
            writer.writerow(
                [true_lbl, *(report.confusion_matrix[true_lbl][pred_lbl] for pred_lbl in ALLOWED_INTENTS)]
            )
    return path


def _write_error_analysis_csv(errors: Sequence[ErrorAnalysisRecord], path: Path) -> Path:
    """Write structured error analysis CSV for every misclassified example."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "benchmark",
                "message_id",
                "message",
                "language_style",
                "difficulty",
                "true_label",
                "predicted_label",
                "classification_source",
                "matched_rules",
                "needs_human_review",
                "why_rule_failed",
                "proposed_correction",
            ]
        )
        for err in errors:
            writer.writerow(
                [
                    err.benchmark,
                    err.message_id,
                    err.message,
                    err.language_style,
                    err.difficulty,
                    err.true_label,
                    err.predicted_label,
                    err.classification_source,
                    err.matched_rules,
                    str(err.needs_human_review),
                    err.why_rule_failed,
                    err.proposed_correction,
                ]
            )
    return path


def _serialize_slice_metrics(slices: dict[str, SliceMetrics]) -> dict[str, dict[str, Any]]:
    return {
        name: {
            "total": s.total,
            "correct": s.correct,
            "accuracy": round(s.accuracy, 4),
            "rules_covered": s.rules_covered,
            "deterministic_rule_coverage_rate": round(s.rule_coverage_rate, 4),
            "human_review_count": s.human_review_count,
            "human_review_rate": round(s.human_review_rate, 4),
        }
        for name, s in slices.items()
    }


def _serialize_benchmark_metrics(result: BenchmarkEvaluationResult) -> dict[str, Any]:
    report = result.report
    return {
        "benchmark_name": result.benchmark_name,
        "classifier_version": CLASSIFIER_VERSION,
        "sample_size": report.total_examples,
        "correct_examples": report.correct_examples,
        "error_count": len(result.errors),
        "accuracy": round(report.accuracy, 4),
        "macro_precision": round(report.macro_precision, 4),
        "macro_recall": round(report.macro_recall, 4),
        "macro_f1": round(report.macro_f1, 4),
        "weighted_precision": round(report.weighted_precision, 4),
        "weighted_recall": round(report.weighted_recall, 4),
        "weighted_f1": round(report.weighted_f1, 4),
        "classification_sources": result.source_counts,
        "deterministic_rule_coverage_count": result.rules_covered_count,
        "deterministic_rule_coverage_rate": round(result.rule_coverage_rate, 4),
        "human_review_recommended_count": result.human_review_count,
        "human_review_rate": round(result.human_review_rate, 4),
        "language_breakdown": _serialize_slice_metrics(result.language_breakdown),
        "difficulty_breakdown": _serialize_slice_metrics(result.difficulty_breakdown),
        "per_class": {
            lbl: {
                "precision": round(m.precision, 4),
                "recall": round(m.recall, 4),
                "f1": round(m.f1, 4),
                "support": m.support,
            }
            for lbl, m in report.per_class.items()
        },
        "confusion_matrix": report.confusion_matrix,
        "errors": [
            {
                "benchmark": err.benchmark,
                "message_id": err.message_id,
                "message": err.message,
                "language_style": err.language_style,
                "difficulty": err.difficulty,
                "true_label": err.true_label,
                "predicted_label": err.predicted_label,
                "classification_source": err.classification_source,
                "matched_rules": err.matched_rules,
                "needs_human_review": err.needs_human_review,
                "why_rule_failed": err.why_rule_failed,
                "proposed_correction": err.proposed_correction,
            }
            for err in result.errors
        ],
        "error_and_human_review_cases": list(result.human_review_items),
    }


def _render_benchmark_markdown(
    result: BenchmarkEvaluationResult,
    *,
    dataset_filename: str,
    title: str,
    is_holdout: bool,
) -> str:
    """Render a comprehensive markdown evaluation report for Dev or Holdout."""
    report = result.report
    benchmark_note = (
        "Independent frozen-classifier evaluation only (`rules.py`, `normalization.py`, and `evidence.py` "
        "were frozen prior to evaluating this set and were never tuned on these messages)."
        if is_holdout
        else "Development benchmark used during rule/normalization refinement (`INTERNAL_EVAL_DATASET`, "
        "40 original examples preserved unchanged). Do NOT treat development accuracy as independent holdout accuracy."
    )

    lines: list[str] = [
        f"# {title}",
        "",
        f"> **Disclosure**: These metrics are measured on an **internally authored bilingual evaluation set** "
        f"(`{report.total_examples}` examples in `{dataset_filename}`), **NOT Beep's official labels**. "
        "Because `data/input/support_messages_200.csv` contains no official ground-truth labels, "
        "**no accuracy percentage is claimed on the 200-message dataset**.",
        f"> **Benchmark Discipline ({CLASSIFIER_VERSION})**: {benchmark_note}",
        "",
        "## 1. Summary Metrics",
        "",
        f"- **Classifier Version**: `{CLASSIFIER_VERSION}`",
        f"- **Sample Size**: {report.total_examples} messages "
        f"({report.total_examples // len(ALLOWED_INTENTS)} per intent across all {len(ALLOWED_INTENTS)} official intents)",
        f"- **Exact Matches / Errors**: {report.correct_examples}/{report.total_examples} exact, {len(result.errors)} errors",
        f"- **Accuracy**: {report.accuracy * 100:.2f}%",
        f"- **Macro Precision / Recall / F1**: {report.macro_precision:.4f} / {report.macro_recall:.4f} / {report.macro_f1:.4f}",
        f"- **Weighted Precision / Recall / F1**: {report.weighted_precision:.4f} / {report.weighted_recall:.4f} / {report.weighted_f1:.4f}",
        f"- **Deterministic Rule Coverage**: {result.rules_covered_count}/{report.total_examples} ({result.rule_coverage_rate * 100:.2f}%)",
        f"- **Human-Review Rate (`needs_human_review=True`)**: {result.human_review_count}/{report.total_examples} ({result.human_review_rate * 100:.2f}%)",
        f"- **Classification Sources**: `{result.source_counts}`",
        "",
        "## 2. Performance by Language",
        "",
        "| Language | Total | Correct | Accuracy | Rule Coverage Rate | Human-Review Rate |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for lang, s in result.language_breakdown.items():
        lines.append(
            f"| `{lang}` | {s.total} | {s.correct} | {s.accuracy * 100:.1f}% | "
            f"{s.rule_coverage_rate * 100:.1f}% ({s.rules_covered}/{s.total}) | "
            f"{s.human_review_rate * 100:.1f}% ({s.human_review_count}/{s.total}) |"
        )

    lines.extend(
        [
            "",
            "## 3. Performance by Difficulty Slice",
            "",
            "| Difficulty | Total | Correct | Accuracy | Rule Coverage Rate | Human-Review Rate |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for diff, s in result.difficulty_breakdown.items():
        lines.append(
            f"| `{diff}` | {s.total} | {s.correct} | {s.accuracy * 100:.1f}% | "
            f"{s.rule_coverage_rate * 100:.1f}% ({s.rules_covered}/{s.total}) | "
            f"{s.human_review_rate * 100:.1f}% ({s.human_review_count}/{s.total}) |"
        )

    lines.extend(
        [
            "",
            "## 4. Per-Intent Precision, Recall & F1",
            "",
            "| Intent | Precision | Recall | F1 | Support |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for lbl in ALLOWED_INTENTS:
        m = report.per_class[lbl]
        lines.append(
            f"| `{lbl}` | {m.precision:.4f} | {m.recall:.4f} | {m.f1:.4f} | {m.support} |"
        )

    lines.extend(
        [
            "",
            "## 5. Confusion Matrix (Rows = True Intent, Columns = Predicted Intent)",
            "",
            "| true \\ pred | " + " | ".join(ALLOWED_INTENTS) + " |",
            "|---|" + "|".join(["---:"] * len(ALLOWED_INTENTS)) + "|",
        ]
    )
    for true_lbl in ALLOWED_INTENTS:
        row_vals = " | ".join(
            str(report.confusion_matrix[true_lbl][pred_lbl]) for pred_lbl in ALLOWED_INTENTS
        )
        lines.append(f"| `{true_lbl}` | {row_vals} |")

    lines.extend(
        [
            "",
            "## 6. Error Analysis (Incorrect Predictions)",
            "",
        ]
    )
    if not result.errors:
        lines.append("No incorrect predictions occurred on this benchmark.")
    else:
        lines.extend(
            [
                "| Message ID | True Label | Predicted Label | Source | Matched Rules | Why Rule Failed | Proposed Correction |",
                "|---|---|---|---|---|---|---|",
            ]
        )
        for err in result.errors:
            lines.append(
                f"| `{err.message_id}` | `{err.true_label}` | `{err.predicted_label}` | "
                f"`{err.classification_source}` | `{err.matched_rules}` | "
                f"{err.why_rule_failed} | {err.proposed_correction} |"
            )

    lines.extend(
        [
            "",
            "## 7. Fallback & Human-Review Queue",
            "",
        ]
    )
    if not result.human_review_items:
        lines.append("No fallback or human-review items occurred.")
    else:
        lines.extend(
            [
                "| Message ID | Language | Difficulty | True Intent | Predicted | Source | Human Review | Message |",
                "|---|---|---|---|---|---|---|---|",
            ]
        )
        for item in result.human_review_items:
            lines.append(
                f"| `{item['eval_id']}` | `{item['language_style']}` | `{item['difficulty']}` | "
                f"`{item['true_intent']}` | `{item['predicted_intent']}` | `{item['source']}` | "
                f"`{item['needs_human_review']}` | {item['message']} |"
            )

    lines.extend(
        [
            "",
            "## 8. Limitations & Recommendations",
            "",
            f"- **Small internal sample ({report.total_examples} examples)**: Designed to stress-test English, Hinglish, abbreviations, typos, negation, short fragments, and overlapping contexts; not a statistically representative sample of Beep's production traffic and **not official Beep labels**.",
            "- **Offline deterministic mode**: Evaluation ran without live Gemini API calls (`ai_classifier=None`), so messages outside deterministic regex rules trigger `source=\"fallback\"` and `needs_human_review=True`.",
            "- **Human review recommendation**: Any message returning `needs_human_review=True` (`source=\"fallback\"`) when Gemini is unavailable should be routed to Gemini AI fallback or a human support agent rather than relying solely on heuristic fallback.",
        ]
    )
    return "\n".join(lines) + "\n"


def _render_xfail_resolution_markdown(
    diagnostic_result: BenchmarkEvaluationResult,
    *,
    resolved_ids: Sequence[str],
) -> str:
    """Render before/after resolution report for the 14 former XFAIL diagnostic cases."""
    by_id_ex = {ex.eval_id: ex for ex in diagnostic_result.dataset}
    active = HybridClassifier(ai_classifier=None, raise_on_ai_error=False)

    lines: list[str] = [
        "# XFAIL Resolution Report (v2.0 -> v3.0 Diagnostic Regression)",
        "",
        "> **Methodology Disclosure**: The 40-example `HO_01`–`HO_40` dataset (`holdout_dataset.csv`) was originally evaluated blindly on `frozen-v2.0-rules-hybrid` (`65.00%` accuracy, `14` fallback misses tracked as strict `XFAIL`). Once inspected to repair those 14 failure mechanisms, it became a **Diagnostic / Regression Benchmark** rather than an untouched holdout. See `fresh_holdout_report.md` for genuine post-upgrade evaluation on `56` unseen examples (`FH_01`–`FH_56`).",
        "",
        "## 1. Aggregate Diagnostic Regression Comparison",
        "",
        "| Metric | Frozen v2.0 (Pre-Fix) | Upgraded v3.0 (Current) | Delta |",
        "|---|---:|---:|---:|",
        f"| Exact Matches | 26/40 (65.00%) | {diagnostic_result.report.correct_examples}/{diagnostic_result.report.total_examples} ({diagnostic_result.report.accuracy * 100:.2f}%) | +{diagnostic_result.report.correct_examples - 26} |",
        f"| Macro F1 | 0.6438 | {diagnostic_result.report.macro_f1:.4f} | +{diagnostic_result.report.macro_f1 - 0.6438:.4f} |",
        f"| Deterministic Rule Coverage | 25.00% (10/40) | {diagnostic_result.rule_coverage_rate * 100:.2f}% ({diagnostic_result.rules_covered_count}/40) | +{diagnostic_result.rule_coverage_rate * 100 - 25.0:.2f}% |",
        f"| Human-Review Fallback Rate | 75.00% (30/40) | {diagnostic_result.human_review_rate * 100:.2f}% ({diagnostic_result.human_review_count}/40) | {diagnostic_result.human_review_rate * 100 - 75.0:.2f}% |",
        f"| Documented XFAIL Errors | 14 | {len(diagnostic_result.errors)} | {len(diagnostic_result.errors) - 14} |",
        "",
        "## 2. Individual Resolution Audit (All 14 Formerly-XFAIL Cases)",
        "",
        "| ID | True Intent | v3.0 Predicted | Source & Conf | Matched Rules | Review Required | Status |",
        "|---|---|---|---:|---|---|---|",
    ]
    for eid in resolved_ids:
        ex = by_id_ex[eid]
        dec = active.classify_decision(ex.message, message_id=eid)
        status = "RESOLVED" if dec.intent == ex.true_intent else "STILL_FAILING"
        rules_str = ", ".join(dec.matched_rules) if dec.matched_rules else "none"
        lines.append(
            f"| `{eid}` | `{ex.true_intent}` | `{dec.intent}` | `{dec.source}` ({dec.confidence:.2f}) | "
            f"`{rules_str}` | `{dec.needs_human_review}` | **{status}** |"
        )

    lines.append("")
    return "\n".join(lines) + _render_benchmark_markdown(
        diagnostic_result,
        dataset_filename="holdout_dataset.csv",
        title="Diagnostic / Regression Benchmark Full Breakdown (HO_01–HO_40)",
        is_holdout=False,
    )


def run_bilingual_evaluation_suite(
    *,
    output_dir: Path | str = DEFAULT_EVAL_OUTPUT_DIR,
    classifier: HybridClassifier | None = None,
) -> BilingualEvaluationSuiteArtifacts:
    """Evaluate v3.0 classifier across Dev (40), Diagnostic (40), and Fresh Frozen Holdout (56)."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    dev_dataset_csv_path = write_evaluation_dataset_csv(
        DEV_EVAL_DATASET, out_dir / "dev_dataset.csv"
    )
    holdout_dataset_csv_path = write_evaluation_dataset_csv(
        DIAGNOSTIC_EVAL_DATASET, out_dir / "holdout_dataset.csv"
    )
    fresh_holdout_dataset_csv_path = write_evaluation_dataset_csv(
        FRESH_HOLDOUT_EVAL_DATASET, out_dir / "fresh_holdout_dataset.csv"
    )
    # Keep evaluation_dataset.csv updated with dev ground truth for backward compatibility.
    write_evaluation_dataset_csv(DEV_EVAL_DATASET, out_dir / "evaluation_dataset.csv")

    dev_examples = load_evaluation_dataset_csv(dev_dataset_csv_path)
    diagnostic_examples = load_evaluation_dataset_csv(holdout_dataset_csv_path)
    fresh_holdout_examples = load_evaluation_dataset_csv(fresh_holdout_dataset_csv_path)

    active_classifier = classifier or HybridClassifier(ai_classifier=None, raise_on_ai_error=False)
    dev_result = evaluate_benchmark("development", dev_examples, classifier=active_classifier)
    diagnostic_result = evaluate_benchmark(
        "diagnostic_regression", diagnostic_examples, classifier=active_classifier
    )
    fresh_holdout_result = evaluate_benchmark(
        "fresh_holdout", fresh_holdout_examples, classifier=active_classifier
    )

    dev_md_content = _render_benchmark_markdown(
        dev_result,
        dataset_filename="dev_dataset.csv",
        title="Development Benchmark Evaluation Report",
        is_holdout=False,
    )
    dev_report_md_path = out_dir / "dev_report.md"
    dev_report_md_path.write_text(dev_md_content, encoding="utf-8")

    final_dev_report_md_path = out_dir / "final_dev_report.md"
    final_dev_report_md_path.write_text(dev_md_content, encoding="utf-8")

    formerly_xfail_ids = (
        "HO_03", "HO_05", "HO_07", "HO_08", "HO_10", "HO_14", "HO_20",
        "HO_21", "HO_25", "HO_32", "HO_33", "HO_35", "HO_36", "HO_37",
    )
    xfail_resolution_report_md_path = out_dir / "xfail_resolution_report.md"
    xfail_resolution_report_md_path.write_text(
        _render_xfail_resolution_markdown(
            diagnostic_result, resolved_ids=formerly_xfail_ids
        ),
        encoding="utf-8",
    )

    fresh_md_content = _render_benchmark_markdown(
        fresh_holdout_result,
        dataset_filename="fresh_holdout_dataset.csv",
        title="Fresh Independent Holdout Benchmark Evaluation Report (56 New Messages)",
        is_holdout=True,
    )
    fresh_holdout_report_md_path = out_dir / "fresh_holdout_report.md"
    fresh_holdout_report_md_path.write_text(fresh_md_content, encoding="utf-8")

    holdout_report_md_path = out_dir / "holdout_report.md"
    holdout_report_md_path.write_text(fresh_md_content, encoding="utf-8")

    dev_cm_path = _write_confusion_matrix_csv(
        dev_result.report, out_dir / "dev_confusion_matrix.csv"
    )
    holdout_cm_path = _write_confusion_matrix_csv(
        diagnostic_result.report, out_dir / "holdout_confusion_matrix.csv"
    )
    fresh_holdout_cm_path = _write_confusion_matrix_csv(
        fresh_holdout_result.report, out_dir / "fresh_holdout_confusion_matrix.csv"
    )
    # Primary top-level confusion_matrix.csv reflects the fresh independent frozen holdout benchmark.
    cm_csv_path = _write_confusion_matrix_csv(
        fresh_holdout_result.report, out_dir / "confusion_matrix.csv"
    )

    all_errors = (
        *dev_result.errors,
        *diagnostic_result.errors,
        *fresh_holdout_result.errors,
    )
    error_analysis_csv_path = _write_error_analysis_csv(
        all_errors, out_dir / "error_analysis.csv"
    )

    dev_payload = _serialize_benchmark_metrics(dev_result)
    diagnostic_payload = _serialize_benchmark_metrics(diagnostic_result)
    fresh_payload = _serialize_benchmark_metrics(fresh_holdout_result)
    metrics_payload: dict[str, Any] = {
        "disclosure": {
            "is_official_beep_labels": False,
            "dataset_type": (
                "Internally authored bilingual benchmarks: Development (40), Diagnostic Regression (40), "
                "and Fresh Frozen Independent Holdout (56)"
            ),
            "classifier_version": CLASSIFIER_VERSION,
            "holdout_rules_frozen": True,
            "dev_vs_holdout_separated": True,
            "production_200_corpus_has_ground_truth": False,
            "production_200_corpus_accuracy_claim": (
                "Not measured: data/input/support_messages_200.csv has no official ground-truth labels."
            ),
        },
        # Top-level summary fields reflect the untouched 56-example Fresh Holdout for scientific integrity.
        **{
            k: v
            for k, v in fresh_payload.items()
            if k not in {"benchmark_name", "classifier_version"}
        },
        "benchmarks": {
            "development": dev_payload,
            "diagnostic_regression": diagnostic_payload,
            "fresh_holdout": fresh_payload,
        },
    }
    metrics_json_path = out_dir / "evaluation_metrics.json"
    metrics_json_path.write_text(json.dumps(metrics_payload, indent=2) + "\n", encoding="utf-8")

    return BilingualEvaluationSuiteArtifacts(
        dev_dataset_csv_path=dev_dataset_csv_path,
        holdout_dataset_csv_path=holdout_dataset_csv_path,
        fresh_holdout_dataset_csv_path=fresh_holdout_dataset_csv_path,
        dev_report_md_path=dev_report_md_path,
        final_dev_report_md_path=final_dev_report_md_path,
        holdout_report_md_path=holdout_report_md_path,
        xfail_resolution_report_md_path=xfail_resolution_report_md_path,
        fresh_holdout_report_md_path=fresh_holdout_report_md_path,
        error_analysis_csv_path=error_analysis_csv_path,
        confusion_matrix_csv_path=cm_csv_path,
        dev_confusion_matrix_csv_path=dev_cm_path,
        holdout_confusion_matrix_csv_path=holdout_cm_path,
        fresh_holdout_confusion_matrix_csv_path=fresh_holdout_cm_path,
        metrics_json_path=metrics_json_path,
        dev_result=dev_result,
        holdout_result=diagnostic_result,
        fresh_holdout_result=fresh_holdout_result,
    )


def run_evaluation_pipeline(
    *,
    dataset: Sequence[EvalExample] = INTERNAL_EVAL_DATASET,
    output_dir: Path | str = DEFAULT_EVAL_OUTPUT_DIR,
    classifier: HybridClassifier | None = None,
) -> EvaluationArtifacts:
    """Run single-dataset evaluation and save backward-compatible artifacts under output_dir."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    dataset_csv_path = write_evaluation_dataset_csv(dataset, out_dir / "evaluation_dataset.csv")
    loaded_examples = load_evaluation_dataset_csv(dataset_csv_path)

    result = evaluate_benchmark("development", loaded_examples, classifier=classifier)
    report = result.report

    cm_csv_path = _write_confusion_matrix_csv(report, out_dir / "confusion_matrix.csv")

    payload = _serialize_benchmark_metrics(result)
    metrics_payload: dict[str, Any] = {
        "disclosure": {
            "is_official_beep_labels": False,
            "dataset_type": "Small internal manually labeled evaluation set",
            "classifier_version": CLASSIFIER_VERSION,
            "production_200_corpus_has_ground_truth": False,
            "production_200_corpus_accuracy_claim": (
                "Not measured: data/input/support_messages_200.csv has no official ground-truth labels."
            ),
        },
        **payload,
    }
    metrics_json_path = out_dir / "evaluation_metrics.json"
    metrics_json_path.write_text(json.dumps(metrics_payload, indent=2) + "\n", encoding="utf-8")

    report_md_path = out_dir / "evaluation_report.md"
    report_md_path.write_text(
        _render_benchmark_markdown(
            result,
            dataset_filename="evaluation_dataset.csv",
            title="Classification Evaluation Report",
            is_holdout=False,
        ),
        encoding="utf-8",
    )

    return EvaluationArtifacts(
        dataset_csv_path=dataset_csv_path,
        metrics_json_path=metrics_json_path,
        confusion_matrix_csv_path=cm_csv_path,
        report_md_path=report_md_path,
        report=report,
        source_counts=result.source_counts,
        human_review_count=result.human_review_count,
    )


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint running both Development (40) and frozen Holdout (40) evaluations."""
    parser = argparse.ArgumentParser(
        description=(
            "Run reproducible bilingual classification evaluation (Development + Holdout) "
            "and save artifacts under data/output/evaluation/."
        )
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_EVAL_OUTPUT_DIR,
        help="Directory for evaluation artifacts (defaults to data/output/evaluation).",
    )
    args = parser.parse_args(argv)
    # Keep single-benchmark backward-compatible evaluation_report.md as well as dev/holdout suite.
    run_evaluation_pipeline(output_dir=args.output_dir)
    suite = run_bilingual_evaluation_suite(output_dir=args.output_dir)
    dev = suite.dev_result
    diag = suite.holdout_result
    fresh = suite.fresh_holdout_result
    print(
        f"[DEV n={dev.report.total_examples}] "
        f"accuracy={dev.report.accuracy * 100:.2f}%, macro_f1={dev.report.macro_f1:.4f}, "
        f"rule_cov={dev.rule_coverage_rate * 100:.1f}%, review_rate={dev.human_review_rate * 100:.1f}%"
    )
    print(
        f"[DIAGNOSTIC n={diag.report.total_examples}] "
        f"accuracy={diag.report.accuracy * 100:.2f}%, macro_f1={diag.report.macro_f1:.4f}, "
        f"rule_cov={diag.rule_coverage_rate * 100:.1f}%, review_rate={diag.human_review_rate * 100:.1f}%"
    )
    print(
        f"[FRESH HOLDOUT n={fresh.report.total_examples}] "
        f"accuracy={fresh.report.accuracy * 100:.2f}%, macro_f1={fresh.report.macro_f1:.4f}, "
        f"rule_cov={fresh.rule_coverage_rate * 100:.1f}%, review_rate={fresh.human_review_rate * 100:.1f}% "
        f"-> {args.output_dir}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
