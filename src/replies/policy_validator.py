"""Policy loader and automated compliance validator for Pehla Kadam draft replies."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from src.config.settings import ALLOWED_INTENTS, ALLOWED_INTENTS_SET, PROJECT_ROOT

DEFAULT_POLICY_PATH: Path = PROJECT_ROOT / "policies" / "reply_policy.txt"
MAX_REPLY_WORDS: int = 59
STOP_MAX_WORDS: int = 20

Language = Literal["english", "hinglish"]

_HINGLISH_MARKERS_RE = re.compile(
    r"\b(?:"
    r"kya|hai|hain|nahi|nhi|mila|milega|milegi|mil|chahiye|galti|ho|gaya|gaye|kiya|"
    r"kab|aa|raha|rahe|rahi|ke|liye|mat|bhejo|baar|bhai|dilwaoge|baad|ka|ki|ko|"
    r"mein|pe|par|kat|khul|khula|paisa|paise|mehenga|kyun|itna|din|pehle|liya|"
    r"tha|jata|karte|aaya|aata|na|wale|wapas|karo|kripya|aap|aapko|hum|aayenge|"
    r"app\s+me|course\s+me"
    r")\b",
    re.IGNORECASE,
)

_IMPOLITE_RE = re.compile(
    r"\b(?:shut\s+up|stupid|idiot|fool|dumb|useless|bakwas|waste\s+of\s+time)\b",
    re.IGNORECASE,
)

_STOP_EXTRA_INFO_RE = re.compile(
    r"\b(?:course|courses|refund|249|1,?499|certificate|help|share|discount|emi|offer|"
    r"price|login|otp|payment|contact|email|phone|call|visit|click|thank|sorry|"
    r"feel\s+free|let\s+us\s+know)\b",
    re.IGNORECASE,
)

# Unicode ranges covering common emojis and pictographs.
_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001F5FF"
    "\U0001F600-\U0001F64F"
    "\U0001F680-\U0001F6FF"
    "\U0001F700-\U0001F77F"
    "\U0001F780-\U0001F7FF"
    "\U0001F800-\U0001F8FF"
    "\U0001F900-\U0001F9FF"
    "\U0001FA00-\U0001FA6F"
    "\U0001FA70-\U0001FAFF"
    "\U00002702-\U000027B0"
    "\U000024C2-\U0001F251"
    "]+",
    flags=re.UNICODE,
)

_INSTANT_REFUND_RE = re.compile(
    r"\b(?:instant(?:ly)?|immediate(?:ly)?|turant|same[\s-]*day)\s+refund\b"
    r"|\brefund\s+(?:immediately|instantly|turant|right\s+away)\b"
    r"|\brefund\b.{0,25}\b(?:within\s+(?:1|2|24)\s+hours?|same\s+day)\b",
    re.IGNORECASE,
)

_UNCONDITIONAL_REFUND_ELIGIBILITY_RE = re.compile(
    r"\b(?:you\s+are\s+eligible\s+for\s+(?:a\s+)?(?:full\s+)?refund"
    r"|your\s+refund\s+(?:is|has\s+been)\s+approved"
    r"|we\s+(?:will|have)\s+(?:issue|process)(?:d)?\s+your\s+(?:full\s+)?refund"
    r"|aap(?:ka)?\s+refund\s+(?:approve|ho\s+jayega|mil\s+jayega)"
    r"|aap\s+refund\s+ke\s+liye\s+eligible\s+hain)\b",
    re.IGNORECASE,
)

_EMPLOYMENT_PROMISE_RE = re.compile(
    r"\b(?:100%\s*(?:job|placement|internship)\s*(?:guarantee|assured|confirm)?|"
    r"(?:we|our\s+course)\s+(?:guarantee|assure|promise)\s+(?:you\s+)?(?:a\s+)?(?:job|placement|internship)|"
    r"guaranteed\s+(?:job|placement|internship)|"
    r"(?:job|placement|internship)\s+(?:assured|guaranteed)|"
    r"assured\s+(?:job|placement|internship)|"
    r"you\s+will\s+(?:definitely\s+)?get\s+(?:a\s+)?(?:job|placement|internship)|"
    r"(?:job|placement|internship)\s+(?:pakka|zaroor)\s+(?:milegi|milega)|"
    r"internship\s+dilwayenge)\b",
    re.IGNORECASE,
)

def detect_language(message: str) -> Language:
    """Detect whether a support message or reply is written in Hinglish or English."""
    if _HINGLISH_MARKERS_RE.search(message):
        return "hinglish"
    return "english"

_NEGATED_EMPLOYMENT_RE = re.compile(
    r"\b(?:do\s+not|don'?t|never|cannot|can'?t|nahi)\b.{0,30}\b(?:guarantee|promise|dete)\b",
    re.IGNORECASE,
)


class PolicyLoadError(ValueError):
    """Raised when the reply policy file is missing or malformed."""


class PolicyValidationError(ValueError):
    """Raised when one or more generated replies violate company policy."""

    def __init__(self, reasons: list[str] | tuple[str, ...]) -> None:
        self.reasons = tuple(reasons)
        super().__init__("; ".join(self.reasons))


@dataclass(frozen=True)
class ReplyPolicy:
    """Structured policy details parsed from policies/reply_policy.txt."""

    raw_text: str
    allowed_intents: tuple[str, ...]
    reversal_days: str
    refund_days: str
    refund_watch_limit: str
    certificate_hours: str
    name_correction_hours: str
    regular_price: str
    data_analytics_price: str
    max_words_exclusive: int


@dataclass(frozen=True)
class ValidationResult:
    """Result of validating a single draft reply against policy."""

    message_id: str
    intent: str
    word_count: int
    is_valid: bool
    reasons: tuple[str, ...] = ()


def load_reply_policy(policy_path: Path | str = DEFAULT_POLICY_PATH) -> ReplyPolicy:
    """Load and parse Pehla Kadam's reply policy from policies/reply_policy.txt."""
    path = Path(policy_path)
    if not path.is_file():
        raise PolicyLoadError(f"Reply policy file not found: {path}")

    raw_text = path.read_text(encoding="utf-8").strip()
    if not raw_text:
        raise PolicyLoadError(f"Reply policy file is empty: {path}")

    intents_match = re.search(r"Intents to use.*?:\s*(.+)", raw_text)
    if not intents_match:
        raise PolicyLoadError("Reply policy file is missing the approved intents line")

    parsed_intents = tuple(
        item.strip() for item in intents_match.group(1).split(",") if item.strip()
    )
    if set(parsed_intents) != ALLOWED_INTENTS_SET or len(parsed_intents) != len(ALLOWED_INTENTS):
        raise PolicyLoadError(
            f"Policy intents {parsed_intents} do not match approved intents {ALLOWED_INTENTS}"
        )

    reversal_match = re.search(r"(\d+\s*-\s*\d+\s*working\s*days)", raw_text, re.IGNORECASE)
    refund_days_match = re.search(r"within\s+(\d+\s*days)", raw_text, re.IGNORECASE)
    watch_limit_match = re.search(r"under\s+(\d+%)", raw_text, re.IGNORECASE)
    cert_hours_match = re.search(r"within\s+(\d+\s*hours)", raw_text, re.IGNORECASE)
    name_hours_match = re.search(r"name\s+corrections\s+take\s+(\d+\s*hours)", raw_text, re.IGNORECASE)
    regular_price_match = re.search(r"(Rs\s*249)", raw_text, re.IGNORECASE)
    da_price_match = re.search(r"Data\s+Analytics\s+Pro\s+(Rs\s*1,?499)", raw_text, re.IGNORECASE)
    words_limit_match = re.search(r"under\s+(\d+)\s+words", raw_text, re.IGNORECASE)

    if not all(
        (
            reversal_match,
            refund_days_match,
            watch_limit_match,
            cert_hours_match,
            name_hours_match,
            regular_price_match,
            da_price_match,
            words_limit_match,
        )
    ):
        raise PolicyLoadError("Reply policy file is missing required policy thresholds or rules")

    return ReplyPolicy(
        raw_text=raw_text,
        allowed_intents=parsed_intents,
        reversal_days=re.sub(r"\s*-\s*", "-", reversal_match.group(1).strip()),
        refund_days=refund_days_match.group(1),
        refund_watch_limit=watch_limit_match.group(1),
        certificate_hours=cert_hours_match.group(1),
        name_correction_hours=name_hours_match.group(1),
        regular_price=regular_price_match.group(1),
        data_analytics_price=da_price_match.group(1),
        max_words_exclusive=int(words_limit_match.group(1)),
    )


def count_words(text: str) -> int:
    """Count whitespace-delimited words in a reply."""
    return len(text.split())


def _has_purchase_date_and_watch_percentage(customer_message: str) -> bool:
    """Return True only when the customer message specifies both purchase timing and % watched."""
    has_date_or_days = bool(
        re.search(
            r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?|\d+\s*(?:din|days?)\s*(?:pehle|ago)|yesterday|kal|today)\b",
            customer_message,
            re.IGNORECASE,
        )
    )
    has_watch_pct = bool(
        re.search(r"\b\d{1,3}\s*%\b", customer_message, re.IGNORECASE)
    )
    return has_date_or_days and has_watch_pct


def validate_reply(
    *,
    message_id: str,
    intent: str,
    draft_reply: str,
    customer_message: str = "",
    policy: ReplyPolicy | None = None,
) -> ValidationResult:
    """Validate a single draft reply against all policy rules and return ValidationResult."""
    resolved_policy = policy or load_reply_policy()
    reasons: list[str] = []

    if intent not in ALLOWED_INTENTS_SET:
        reasons.append(f"Intent {intent!r} is not an approved intent")

    stripped = draft_reply.strip() if isinstance(draft_reply, str) else ""
    if not stripped:
        return ValidationResult(
            message_id=message_id,
            intent=intent,
            word_count=0,
            is_valid=False,
            reasons=("Draft reply is empty",),
        )

    word_count = count_words(stripped)
    max_allowed_words = min(MAX_REPLY_WORDS, resolved_policy.max_words_exclusive - 1)
    if word_count > max_allowed_words:
        reasons.append(
            f"Word count {word_count} exceeds maximum allowed {max_allowed_words} words"
        )

    if _EMOJI_RE.search(stripped):
        reasons.append("Reply must not contain emojis")

    if _IMPOLITE_RE.search(stripped):
        reasons.append("Reply must remain polite and professional")

    if customer_message and customer_message.strip():
        expected_lang = detect_language(customer_message)
        actual_lang = detect_language(stripped)
        if expected_lang != actual_lang:
            reasons.append(
                f"Language mismatch: customer wrote {expected_lang}, but reply is {actual_lang}"
            )

    lower = stripped.lower()

    if intent == "stop_messages":
        if "\n" in stripped or "\r" in stripped:
            reasons.append("STOP reply must be a single line")
        if "?" in stripped:
            reasons.append("STOP reply must confirm unsubscribe only without follow-up questions")
        sentences = [part.strip() for part in re.split(r"[.!?]+", stripped) if part.strip()]
        if len(sentences) > 1:
            reasons.append("STOP reply must be exactly one short confirmation sentence")
        if word_count > STOP_MAX_WORDS:
            reasons.append(
                f"STOP reply length {word_count} exceeds short one-line limit of {STOP_MAX_WORDS} words"
            )
        if not re.search(r"\bunsubscribe[d]?\b", lower):
            reasons.append("STOP reply must explicitly confirm unsubscribe")
        if _STOP_EXTRA_INFO_RE.search(stripped):
            reasons.append("STOP reply must contain only unsubscribe confirmation and nothing else")

    elif intent == "payment_failed":
        if not re.search(r"\b5\s*[-–to]+\s*7\s+working\s+days\b", lower):
            reasons.append("Payment failure reply must mention 5-7 working days auto-reversal")
        if not re.search(r"\bupi\b.*\btransaction\s+id\b", lower) or not re.search(
            r"\b(?:share|provide|send|give|bhej|bata)\b", lower
        ) or re.search(
            r"\b(?:do\s+not|don'?t|mat|never)\s+(?:share|provide|send)\b.{0,25}\bupi\b", lower
        ):
            reasons.append("Payment failure reply must request the UPI transaction ID")
        if _INSTANT_REFUND_RE.search(stripped):
            reasons.append("Payment failure reply must never promise an instant refund")

    elif intent == "refund_request":
        if not re.search(r"\bfull\s+refund\b", lower):
            reasons.append("Refund reply must state the full refund rule")
        if not re.search(r"\b7\s*days\b", lower):
            reasons.append("Refund reply must mention the 7 days purchase window")
        if "30%" not in lower:
            reasons.append("Refund reply must mention the 30% course watched threshold")
        if not re.search(
            r"\b(?:no\s+refund|refund\s+(?:not\s+applicable|is\s+not\s+available|nahi\s+(?:milta|hota|milega|hoga)))\b",
            lower,
        ):
            reasons.append("Refund reply must state that otherwise no refund applies")
        if not re.search(r"\bcourse\s+switch\b", lower):
            reasons.append("Refund reply must offer a course switch when refund is ineligible")
        if _INSTANT_REFUND_RE.search(stripped):
            reasons.append("Refund reply must not promise an instant refund")
        if not _has_purchase_date_and_watch_percentage(customer_message):
            if _UNCONDITIONAL_REFUND_ELIGIBILITY_RE.search(stripped):
                reasons.append(
                    "Refund reply must not assume or claim eligibility when purchase date or watched percentage is unknown"
                )

    elif intent == "certificate_not_received":
        if not re.search(r"\b24\s*hours\b", lower) or not re.search(
            r"\b(?:final\s+test|passing|test\s+pass)\b", lower
        ):
            reasons.append(
                "Certificate reply must state the 24 hours issuance timeline after passing final test"
            )
        if not re.search(r"\b48\s*hours\b", lower) or not re.search(
            r"\bname\s+corrections?\b", lower
        ):
            reasons.append("Certificate reply must state the 48 hours name correction timeline")

    elif intent == "job_guarantee_question":
        # Check for affirmative job/placement/internship promises while permitting explicit negation.
        for match in _EMPLOYMENT_PROMISE_RE.finditer(stripped):
            context_start = max(0, match.start() - 35)
            snippet = stripped[context_start : match.end()]
            if not _NEGATED_EMPLOYMENT_RE.search(snippet):
                reasons.append(
                    "Job guarantee reply must never promise a job, placement, or internship"
                )
                break
        for required_term in ("skill", "certificate", "practice"):
            if required_term not in lower:
                reasons.append(
                    f"Job guarantee reply must explain what the course provides (missing {required_term!r})"
                )

    elif intent == "price_question":
        if not re.search(r"\b(?:rs\.?\s*)?249\b", lower):
            reasons.append("Price reply must include regular course price Rs 249")
        if not re.search(r"\bdata\s+analytics\s+pro\b", lower) or not re.search(
            r"\b(?:rs\.?\s*)?1,?499\b", lower
        ):
            reasons.append("Price reply must include Data Analytics Pro price Rs 1,499")
        if not re.search(
            r"\b(?:no|koi)\s+discount\s+codes?\b|\bdiscount\s+codes?\s+(?:are\s+)?(?:not\s+available|unavailable|nahi)\b",
            lower,
        ) or re.search(r"\b(?:use|apply)\s+(?:coupon|discount)?\s*code\b", lower):
            reasons.append("Price reply must state that no discount codes are currently available")
        if not re.search(
            r"\bemi\s+(?:is\s+|option\s+(?:bhi\s+)?)?(?:not\s+available|unavailable|available\s+nahi)\b|\bno\s+emi\b",
            lower,
        ):
            reasons.append("Price reply must state that EMI is not available")

    return ValidationResult(
        message_id=message_id,
        intent=intent,
        word_count=word_count,
        is_valid=len(reasons) == 0,
        reasons=tuple(reasons),
    )


def validate_reply_batch(
    records: list[tuple[str, str, str, str]] | tuple[tuple[str, str, str, str], ...],
    *,
    expected_count: int | None = 10,
    policy: ReplyPolicy | None = None,
) -> list[ValidationResult]:
    """Validate a batch of (message_id, intent, draft_reply, customer_message) tuples.

    Raises PolicyValidationError if any record fails validation, IDs are duplicated,
    or expected_count does not match.
    """
    resolved_policy = policy or load_reply_policy()
    if expected_count is not None and len(records) != expected_count:
        raise PolicyValidationError(
            [f"Expected exactly {expected_count} replies, got {len(records)}"]
        )

    seen_ids: set[str] = set()
    results: list[ValidationResult] = []
    errors: list[str] = []

    for message_id, intent, draft_reply, customer_message in records:
        normalized_id = message_id.strip()
        if not normalized_id:
            errors.append("Encountered empty message_id in reply batch")
            continue
        if normalized_id in seen_ids:
            errors.append(f"Duplicate message_id in reply batch: {message_id!r}")
            continue
        seen_ids.add(normalized_id)

        result = validate_reply(
            message_id=message_id,
            intent=intent,
            draft_reply=draft_reply,
            customer_message=customer_message,
            policy=resolved_policy,
        )
        results.append(result)
        if not result.is_valid:
            errors.append(
                f"{message_id} ({intent}): " + "; ".join(result.reasons)
            )

    if errors:
        raise PolicyValidationError(errors)

    return results
