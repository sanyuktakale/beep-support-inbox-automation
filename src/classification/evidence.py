"""Stage 2 intent evidence extraction for English and Hinglish support messages."""

from __future__ import annotations

import re
from dataclasses import dataclass

from src.classification.normalization import normalize_text
from src.config.settings import ALLOWED_INTENTS


@dataclass(frozen=True)
class IntentEvidence:
    """Structured clues and per-intent evidence extracted from a support message."""

    normalized_text: str
    positive_keywords: dict[str, tuple[str, ...]]
    context_phrases: dict[str, tuple[str, ...]]
    negative_phrases: dict[str, tuple[str, ...]]
    amounts_and_payment_clues: tuple[str, ...]
    course_and_module_clues: tuple[str, ...]
    auth_and_otp_clues: tuple[str, ...]
    refund_and_cancel_clues: tuple[str, ...]
    certificate_and_test_clues: tuple[str, ...]
    career_and_placement_clues: tuple[str, ...]
    pricing_discount_emi_clues: tuple[str, ...]
    opt_out_clues: tuple[str, ...]
    provisional_scores: dict[str, float]

    def summary_items(self) -> tuple[str, ...]:
        """Return compact human-readable clue tokens for audit logging and CSVs."""
        buckets = (
            ("payment", self.amounts_and_payment_clues),
            ("course", self.course_and_module_clues),
            ("auth", self.auth_and_otp_clues),
            ("refund", self.refund_and_cancel_clues),
            ("certificate", self.certificate_and_test_clues),
            ("career", self.career_and_placement_clues),
            ("pricing", self.pricing_discount_emi_clues),
            ("opt_out", self.opt_out_clues),
        )
        items: list[str] = []
        for label, clues in buckets:
            if clues:
                items.append(f"{label}:{'|'.join(clues)}")
        return tuple(items)


_CLUE_PATTERNS: dict[str, tuple[tuple[str, re.Pattern[str]], ...]] = {
    "payment": (
        ("upi_gateway", re.compile(r"\b(?:upi|gpay|phonepe|paytm|netbanking|card)\b")),
        ("paid", re.compile(r"\b(?:paid|pay\s+kiya)\b")),
        ("payment_word", re.compile(r"\b(?:payment|transaction|txn)\b")),
        ("debited_deducted", re.compile(r"\b(?:debited|deducted|kat\s+gaya|kat\s+gaye|cut\s+hua|amount\s+gone|money\s+left\s+(?:my\s+)?(?:bank\s+)?account)\b")),
        ("failed_pending", re.compile(r"\b(?:failed|fail|pending|stuck|declined|waiting|did\s*not\s+activate|didnt\s+activate|pay\s+now\s+button)\b")),
    ),
    "course": (
        ("course_module", re.compile(r"\b(?:course|module|lesson|chapter|week|unit|video|videos|audio|app|pdf\s+notes?|slides?|workbook)\b")),
        ("locked", re.compile(r"\blocked\b|\bunlock\b")),
        ("playback_visibility", re.compile(r"\b(?:not\s+loading|not\s+playing|stopped\s+working|play\s+nahi|khul\s+nahi\s+raha|open\s+nahi\s+ho\s+raha|wont\s+open|dikh\s+nahi\s+raha|missing)\b")),
        ("purchased_find", re.compile(r"\b(?:where\s+(?:do\s+i|to)\s+find|purchased\s+course)\b")),
    ),
    "auth": (
        ("otp", re.compile(r"\botp\b")),
        ("login_logout", re.compile(r"\b(?:login|log\s*in|logout|log\s*out|login\s+loop)\b")),
        ("password_reset", re.compile(r"\b(?:password|forgot\s+password|reset\s+email)\b")),
        ("user_account_error", re.compile(r"\b(?:user\s+not\s+found|user\s+invalid|account\s+khul\s+nahi\s+raha|(?:id|account)\s+block(?:ed)?)\b")),
    ),
    "refund": (
        ("refund", re.compile(r"\brefund\b")),
        ("cancel_order", re.compile(r"\bcancel\s+(?:my\s+)?(?:order|purchase|course)\b")),
        ("money_back", re.compile(r"\b(?:return\s+(?:my\s+)?money|money\s+back|paise?\s+(?:wapas|lauta)|get\s+it\s+reversed)\b")),
        ("by_mistake", re.compile(r"\b(?:by\s+mistake|mistakenly|galti\s+se|not\s+useful|kaam\s+ka\s+nahi|wrong\s+(?:batch|course))\b")),
    ),
    "certificate": (
        ("certificate", re.compile(r"\bcertificate\b")),
        ("test_completion", re.compile(r"\b(?:final\s+test|test\s+pass|completed\s+course|finished\s+all\s+modules)\b")),
        ("download_pdf", re.compile(r"\b(?:pdf(?!\s+notes?)|download\s+link|kab\s+milega|nahi\s+aaya|never\s+came)\b")),
        ("name_correction", re.compile(r"\b(?:name\s+(?:spelling|galat|wrong|correction)|correction)\b")),
    ),
    "career": (
        ("job_placement", re.compile(r"\b(?:job|placement|naukri|salary\s+package|shortlisted|refer\s+students?)\b")),
        ("internship", re.compile(r"\binternship\b")),
        ("career", re.compile(r"\bcareer\b")),
        ("companies_call", re.compile(r"\bcompanies\s+(?:call|hire|recruit)\b")),
        ("guarantee", re.compile(r"\b(?:guarantee|100%)\b")),
    ),
    "pricing": (
        ("price_fee", re.compile(r"\b(?:price|fees?|cost|charges?|kitne\s+ka|249|1,?499)\b")),
        ("discount", re.compile(r"\b(?:discount|coupon|code)\b")),
        ("emi_installment", re.compile(r"\b(?:emi|installment|ek\s+saath\s+dena)\b")),
        ("expensive", re.compile(r"\b(?:mehenga|expensive|costly)\b")),
    ),
    "opt_out": (
        ("unsubscribe", re.compile(r"\bunsubscribe\b")),
        ("stop", re.compile(r"\bstop\b")),
        ("remove_number", re.compile(r"\b(?:remove|delete)\s+(?:my|this|me)\s+(?:number|phone|from\s+(?:your\s+)?(?:promotional\s+)?(?:broadcast|mailing)?\s*list)\b|\bnumber\s+(?:hatao|hata\s+do)\b|\bbroadcast\s+list\b")),
        ("mat_bhejo", re.compile(r"\bmat\s+bhejo\b|\bband\s+karo\b")),
        ("dont_ping_send", re.compile(r"\b(?:dont|do\s+not|stop)\s+(?:ping|send(?:ing)?|message|text)\b")),
    ),
}

_CONTEXT_PHRASE_CHECKS: dict[str, tuple[tuple[str, re.Pattern[str]], ...]] = {
    "payment_failed": (
        ("payment_or_txn_failed", re.compile(r"\b(?:payment|transaction|txn)\s+(?:failed|fail|pending|declined)\b")),
        ("debited_no_access", re.compile(r"\b(?:debited|deducted|kat\s+gaya|amount\s+gone)\b")),
    ),
    "refund_request": (
        ("explicit_refund_intent", re.compile(r"\b(?:need|want|chahiye|process)\b.*\brefund\b|\brefund\b")),
        ("mistake_or_money_back", re.compile(r"\b(?:by\s+mistake|galti\s+se|cancel\s+(?:my\s+)?order|money\s+back|return\s+(?:my\s+)?money)\b")),
    ),
    "certificate_not_received": (
        ("certificate_status", re.compile(r"\bcertificate\b.*\b(?:never\s+came|not\s+received|kab\s+milega|nahi\s+aaya|download|link|pdf|correction|spelling|galat)\b")),
        ("test_pass_cert", re.compile(r"\b(?:test\s+pass|completed\s+(?:the\s+)?course|finished\s+all\s+modules)\b.*\bcertificate\b")),
    ),
    "login_issue": (
        ("otp_or_login_fail", re.compile(r"\b(?:otp\b.*\bnahi|login\s+loop|cannot\s+login|cant\s+login|forgot\s+password|no\s+reset\s+email)\b")),
        ("account_user_error", re.compile(r"\b(?:user\s+not\s+found|user\s+invalid|account\s+khul\s+nahi\s+raha)\b")),
    ),
    "course_access": (
        ("locked_even_after_payment", re.compile(r"\blocked\s+even\s+after\s+payment\b|\b(?:module|lesson|course)\s*\d*\s*(?:is\s+)?locked\b")),
        ("content_access_issue", re.compile(r"\b(?:videos?\s+(?:are\s+)?not\s+loading|videos?\s+load\s+nahi|audio\s+missing|course\s+khul\s+nahi\s+raha)\b")),
    ),
    "price_question": (
        ("price_discount_emi", re.compile(r"\b(?:price\s+kya\s+hai|student\s+discount|discount\s+code|emi\s+option|installment|itna\s+mehenga)\b")),
    ),
    "job_guarantee_question": (
        ("job_career_after_course", re.compile(r"\b(?:job|placement|internship)\s+(?:guarantee|dilwaoge|milegi)\b|\b(?:course|certificate)\s+ke\s+baad\s+(?:career|job|companies)\b|\bafter\s+certificate\s+will\s+companies\s+call\b")),
    ),
    "stop_messages": (
        ("explicit_opt_out", re.compile(r"\b(?:unsubscribe|remove\s+my\s+number|mat\s+bhejo\s+message|stop\s+sending\s+messages|dont\s+ping\s+me)\b")),
    ),
}

_NEGATIVE_PHRASE_CHECKS: dict[str, tuple[tuple[str, re.Pattern[str]], ...]] = {
    "payment_failed": (
        ("even_after_payment", re.compile(r"\beven\s+after\s+payment\b|\balready\s+(?:cleared|paid)\b.*\bunlock\b")),
        ("explicit_refund", re.compile(r"\b(?:refund|by\s+mistake|galti\s+se|cancel\s+my\s+order|wrong\s+batch|get\s+it\s+reversed)\b")),
    ),
    "certificate_not_received": (
        ("companies_call_or_job", re.compile(r"\b(?:companies\s+(?:call|hire)|job|placement|internship|career|naukri)\b")),
    ),
    "stop_messages": (
        ("playback_stopped", re.compile(r"\b(?:stopped\s+(?:loading|playing|working)|dont\s+stop\s+my\s+course)\b")),
    ),
    "course_access": (
        ("payment_failure_context", re.compile(r"\b(?:payment\s+failed|transaction\s+failed|debited|deducted|kat\s+gaya|payment\s+pending)\b")),
        ("account_login_context", re.compile(r"\b(?:user\s+not\s+found|user\s+invalid|account\s+khul\s+nahi\s+raha)\b")),
    ),
}


def _match_clues(text: str, specs: tuple[tuple[str, re.Pattern[str]], ...]) -> tuple[str, ...]:
    return tuple(name for name, pattern in specs if pattern.search(text))


def extract_intent_evidence(message: str) -> IntentEvidence:
    """Extract positive, contextual, negative, and domain clues from a support message."""
    normalized = normalize_text(message)

    payment_clues = _match_clues(normalized, _CLUE_PATTERNS["payment"])
    course_clues = _match_clues(normalized, _CLUE_PATTERNS["course"])
    auth_clues = _match_clues(normalized, _CLUE_PATTERNS["auth"])
    refund_clues = _match_clues(normalized, _CLUE_PATTERNS["refund"])
    cert_clues = _match_clues(normalized, _CLUE_PATTERNS["certificate"])
    career_clues = _match_clues(normalized, _CLUE_PATTERNS["career"])
    pricing_clues = _match_clues(normalized, _CLUE_PATTERNS["pricing"])
    opt_out_clues = _match_clues(normalized, _CLUE_PATTERNS["opt_out"])

    positive_keywords: dict[str, tuple[str, ...]] = {
        "payment_failed": payment_clues,
        "refund_request": refund_clues,
        "certificate_not_received": cert_clues,
        "login_issue": auth_clues,
        "course_access": course_clues,
        "price_question": pricing_clues,
        "job_guarantee_question": career_clues,
        "stop_messages": opt_out_clues,
    }

    context_phrases: dict[str, tuple[str, ...]] = {
        intent: _match_clues(normalized, _CONTEXT_PHRASE_CHECKS.get(intent, ()))
        for intent in ALLOWED_INTENTS
    }
    negative_phrases: dict[str, tuple[str, ...]] = {
        intent: _match_clues(normalized, _NEGATIVE_PHRASE_CHECKS.get(intent, ()))
        for intent in ALLOWED_INTENTS
    }

    provisional_scores: dict[str, float] = {}
    for intent in ALLOWED_INTENTS:
        pos_score = len(positive_keywords[intent]) * 0.25 + len(context_phrases[intent]) * 0.45
        neg_penalty = len(negative_phrases[intent]) * 0.50
        # Slight disambiguation: payment amount 1499 with installment/discount favors pricing, not payment failure.
        if intent == "payment_failed" and pricing_clues and not any(
            c in payment_clues for c in ("debited_deducted", "failed_pending", "upi_gateway")
        ):
            neg_penalty += 0.40
        provisional_scores[intent] = round(max(0.0, pos_score - neg_penalty), 4)

    return IntentEvidence(
        normalized_text=normalized,
        positive_keywords=positive_keywords,
        context_phrases=context_phrases,
        negative_phrases=negative_phrases,
        amounts_and_payment_clues=payment_clues,
        course_and_module_clues=course_clues,
        auth_and_otp_clues=auth_clues,
        refund_and_cancel_clues=refund_clues,
        certificate_and_test_clues=cert_clues,
        career_and_placement_clues=career_clues,
        pricing_discount_emi_clues=pricing_clues,
        opt_out_clues=opt_out_clues,
        provisional_scores=provisional_scores,
    )
