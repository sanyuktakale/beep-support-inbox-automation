"""Deterministic bilingual (English and Hinglish) classification rules and precedence."""

from __future__ import annotations

import re
from dataclasses import dataclass

from src.classification.evidence import IntentEvidence, extract_intent_evidence
from src.classification.normalization import normalize_text
from src.config.settings import ALLOWED_INTENTS_SET


@dataclass(frozen=True)
class RuleMatch:
    """Result of a deterministic rule match with calibrated confidence."""

    intent: str
    rule_name: str
    confidence: float = 0.90
    matched_rules: tuple[str, ...] = ()
    evidence: IntentEvidence | None = None


@dataclass(frozen=True)
class _RuleSpec:
    name: str
    intent: str
    confidence: float
    patterns: tuple[re.Pattern[str], ...]
    negative_patterns: tuple[re.Pattern[str], ...] = ()


_FILLER_PREFIX_RE = re.compile(
    r"^(?:please\s+reply|please\s+help|urgent|hello\s+sir|hello|hi|sir|bhai|dear)\b[\s,!.:?-]*",
    re.IGNORECASE,
)
_FILLER_SUFFIX_RE = re.compile(
    r"[\s,!.:?-]*\b(?:asap|thanks|thank\s+you|please)\b[\s,!.:?-]*$",
    re.IGNORECASE,
)


def _strip_conversational_wrappers(text: str) -> str:
    """Strip common greeting/urgency wrappers to detect standalone directives like STOP."""
    stripped = text
    for _ in range(4):
        updated = _FILLER_PREFIX_RE.sub("", stripped).strip()
        updated = _FILLER_SUFFIX_RE.sub("", updated).strip()
        if updated == stripped:
            break
        stripped = updated
    return re.sub(r"^[\s,!.:?-]+|[\s,!.:?-]+$", "", stripped)


def _compile_patterns(raw_patterns: tuple[str, ...]) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(pattern, re.IGNORECASE) for pattern in raw_patterns)


# Ordered by strict precedence so overlapping contexts resolve deterministically.
_RULES: tuple[_RuleSpec, ...] = (
    _RuleSpec(
        name="stop_opt_out_phrases",
        intent="stop_messages",
        confidence=0.95,
        patterns=_compile_patterns(
            (
                r"\bunsubscribe\b",
                r"\b(?:remove|delete)\s+(?:my|this)\s+(?:number|phone|contact)\b",
                r"\bnumber\s+(?:hatao|hata\s+do|remove\s+karo|delete\s+karo)\b",
                r"\b(?:please\s+)?(?:stop|dont|do\s+not|band\s+karo)\s+(?:send(?:ing)?|bhej\w*)\s+(?:me\s+)?(?:messages?|sms|whatsapp)\b",
                r"\b(?:messages?|sms|whatsapp)\s+(?:band\s+karo|mat\s+bhejo|stop\s+karo)\b",
                r"\b(?:please\s+)?(?:dont|do\s+not|stop)\s+(?:ping|text|message|bother)\s+me\b",
                r"\b(?:remove|delete)\s+me\s+from\s+(?:your\s+)?(?:promotional\s+)?(?:broadcast|mailing|whatsapp|message)?\s*list\b",
                r"\bmat\s+bhejo\s+(?:messages?)\b",
                r"\bmat\s+bhejo\b.*\b(?:messages?|sms|whatsapp|notifications?)\b",
                r"\b(?:messages?|sms|whatsapp|notifications?)\b.*\bmat\s+bhejo\b",
                r"\b(?:stop|unsubscribe)\s+(?:messages?|alerts?|notifications?|whatsapp)\b",
            )
        ),
        negative_patterns=_compile_patterns(
            (
                r"\b(?:dont|do\s+not)\s+stop\s+my\s+(?:course|access)\b",
                r"\b(?:videos?|audio|app|course|module|lesson)\s+stopped\b",
            )
        ),
    ),
    _RuleSpec(
        name="refund_explicit",
        intent="refund_request",
        confidence=0.95,
        patterns=_compile_patterns(
            (
                r"\b(?:bought|purchased|buy\s+ho\s+gaya|le\s+liya)\b.*\b(?:by\s+mistake|mistakenly|galti\s+se)\b",
                r"\b(?:by\s+mistake|galti\s+se|2\s+baar)\b.*\b(?:bought|purchased|buy|buy\s+ho\s+gaya|le\s+liya|refund)\b",
                r"\bcancel\s+(?:my\s+)?order\b.*\b(?:return\s+(?:my\s+)?money|refund)\b",
                r"\b(?:want|need|give(?:\s+me)?|chahiye)\s+(?:a\s+)?refund\b",
                r"\brefund\s+(?:chahiye|process|policy|karo|kar\s+do|status|request|milega)\b",
                r"\b(?:return\s+(?:my\s+)?money|money\s+back|paise?\s+wapas|paise?\s+(?:lauta|wapas)\s+(?:do|karo|chahiye|milega))\b",
                r"\bwrong\s+(?:batch|course|plan)\b.*\b(?:revers\w*|refund|return|back)\b|\b(?:get\s+it|payment)\s+reversed\b|\breverse\s+(?:my\s+)?payment\b",
                r"\bcourse\s+not\s+useful\b.*\brefund\b",
            )
        ),
    ),
    _RuleSpec(
        name="payment_failed_and_deducted",
        intent="payment_failed",
        confidence=0.94,
        patterns=_compile_patterns(
            (
                r"\b(?:payment|transaction|txn)\s+(?:failed|fail|unsuccessful|declined|stuck)\b",
                r"\b(?:shows?|showing|status|dikha\s+raha)\s+(?:payment\s+)?pending\b",
                r"\bpayment\s+pending\b",
                r"\b(?:money|amount|rs\.?|rupees?|paisa|paise)\s+(?:was\s+|got\s+|is\s+)?(?:debited|deducted|gone|cut(?:\s+hua)?)\b",
                r"\b(?:money|amount)\s+left\s+(?:my\s+)?(?:bank\s+)?account\b.*\b(?:not\s+activate|did\s*not\s+activate|didnt\s+activate|no\s+access)\b",
                r"\b(?:fee|fees|payment)\s+pay\s+ki\b.*\b(?:abhi\s+bhi|still)\b.*\bpay\b",
                r"\b(?:paisa|paise|amount|rupees?)\s+kat\s+(?:gaya|gaye|gye)\b",
                r"\b(?:debited|deducted|kat\s+gaya|kat\s+gaye|cut\s+hua)\b.*\b(?:access\s+nahi|nahi\s+mila|nahi\s+khula|not\s+received|no\s+access|failed)\b",
                r"\b(?:upi|gpay|phonepe|paytm|card|netbanking)\b.*\b(?:pay\s+kiya|paid|debited|deducted|kat\s+gaya|kat\s+gaye)\b.*\b(?:access\s+nahi|nahi\s+mila|nahi\s+khula|failed|pending)\b",
            )
        ),
        negative_patterns=_compile_patterns((r"\beven\s+after\s+(?:successful\s+)?payment\b",)),
    ),
    _RuleSpec(
        name="refund_general",
        intent="refund_request",
        confidence=0.88,
        patterns=_compile_patterns(
            (
                r"\brefund\b",
                r"\bcancel\s+(?:my\s+)?(?:order|purchase|subscription|course)\b",
            )
        ),
    ),
    _RuleSpec(
        name="job_guarantee_and_placement",
        intent="job_guarantee_question",
        confidence=0.93,
        patterns=_compile_patterns(
            (
                r"\b(?:job|placement|naukri)\s+(?:guarantee|assurance|milegi|milega|mil\s+jayegi|lag\s+jayegi|support|assistance)\b",
                r"\b100%\s*(?:job|placement)\b",
                r"\b(?:do\s+you|will\s+you|kya\s+aap)\s+(?:give|provide|offer|guarantee|dilwaoge)\s+(?:a\s+)?(?:job|placement|internship)\b",
                r"\binternship\b.*\b(?:dilwaoge|milegi|milega|provide|guarantee|baad|after)\b",
                r"\b(?:provide|give|offer|get)\s+(?:an?\s+)?internship\b",
                r"\b(?:will\s+)?companies\s+(?:call|hire|recruit|aayengi)\b",
                r"\bplacement\b.*\b(?:scene|salary|package)\b|\bsalary\s+package\b",
                r"\b(?:shortlist(?:ed)?|refer\s+students?|job\s+referrals?)\b",
                r"\bnaukri\s+(?:lagne|lagti|milegi|chances?)\b",
                r"\b(?:course|certificate)\s+ke\s+baad\s+(?:career|job|placement|naukri|companies|internship)\b",
                r"\b(?:kya\s+milega|career)\b.*\bcourse\s+ke\s+baad\b",
                r"\bcourse\s+ke\s+baad\b.*\b(?:kya\s+milega|career)\b",
                r"\bcareer\s+me(?:in)?\s+kya\s+milega\b",
                r"\b(?:after|post)\s+(?:the\s+)?(?:course|certificate)\b.*\b(?:job|placement|companies|hire|call)\b",
            )
        ),
    ),
    _RuleSpec(
        name="certificate_delivery_and_download",
        intent="certificate_not_received",
        confidence=0.92,
        patterns=_compile_patterns(
            (
                r"\bcertificate\b.*\b(?:not\s+received|never\s+came|didnt\s+(?:get|receive)|not\s+got|missing|nahi\s+aaya|nahi\s+mila|kab\s+milega|where\s+is|download|link\s+not\s+working|pdf|name\s+correction|spelling\s+galat|correction)\b",
                r"\b(?:where\s+is|kab\s+milega|didnt\s+get|not\s+received|nahi\s+aaya|nahi\s+mila)\b.*\bcertificate\b",
                r"\b(?:test\s+pass|passed\s+(?:the\s+)?(?:final\s+)?test|completed\s+(?:the\s+)?course|finished\s+all\s+modules)\b.*\bcertificate\b",
                r"\bcertificate\s+(?:pdf|download|link|name\s+correction)\b",
                r"\bno\s+certificate\b",
            )
        ),
        negative_patterns=_compile_patterns(
            (r"\bcompanies\s+(?:call|hire)\b|\b(?:job|placement|internship)\s+guarantee\b|\bnaukri\b",)
        ),
    ),
    _RuleSpec(
        name="login_and_auth_issues",
        intent="login_issue",
        confidence=0.92,
        patterns=_compile_patterns(
            (
                r"\botp\b.*\b(?:nahi\s+aa\s+raha|nahi\s+aaya|not\s+(?:coming|received|arriving)|issue|problem|fail)\b",
                r"\b(?:no|not\s+receiving|didnt\s+get)\s+otp\b",
                r"\b(?:cannot|cant|unable\s+to)\s+log\s*in\b",
                r"\blog\s*in\s+loop\b",
                r"\blog\s*in\s+karte\s+hi\s+log\s*out\b",
                r"\b(?:keeps?\s+logging\s+out|auto\s*logout)\b",
                r"\buser\s+(?:not\s+found|invalid)\b",
                r"\b(?:id|account|user)\s+(?:block(?:ed)?|disable[d]?|suspend(?:ed)?)\b",
                r"\baccount\s+(?:khul\s+nahi\s+raha|nahi\s+khul\s+raha|open\s+nahi\s+ho\s+raha)\b",
                r"\bforgot\s+password\b",
                r"\bno\s+reset\s+(?:email|link)\b",
                r"\bpassword\s+reset\b.*\b(?:not\s+working|no\s+email|nahi\s+aaya|nahi\s+ho\s+raha|issue)\b",
                r"\blog\s*in\b.*\b(?:issue|problem|error|nahi\s+ho\s+raha|not\s+working|fail)\b",
            )
        ),
    ),
    _RuleSpec(
        name="course_and_content_access",
        intent="course_access",
        confidence=0.91,
        patterns=_compile_patterns(
            (
                r"\b(?:module|lesson|chapter|week|unit|section|course)\s*\d*\s*(?:is\s+)?locked\b",
                r"\bunlock\s+(?:the\s+)?(?:bonus\s+)?(?:lessons?|modules?|chapters?|course)\b",
                r"\b(?:pdf\s+notes?|notes|slides?|workbook|material)\b.*\b(?:wont|will\s+not|not|nahi)\s+(?:open|opening|load|loading|download)\b",
                r"\b(?:videos?|lectures?|classes?|recordings?|lessons?|audio)\s+(?:are\s+|is\s+)?(?:not\s+(?:loading|playing|working|opening)|stopped\s+(?:loading|playing|working))\b",
                r"\b(?:videos?|lessons?|lectures?|classes?)\s+(?:play|load|open|chal)\s+nahi(?:\s+ho\s+(?:raha|rahi)|(?:\s+(?:raha|rahi)))?\b",
                r"\b(?:audio|sound|voice)\s+(?:is\s+)?(?:missing|not\s+working|no\s+audio)\b",
                r"\bwhere\s+(?:do\s+i|to)\s+find\s+(?:my\s+)?(?:purchased\s+)?course\b",
                r"\bcourse\s+(?:khul\s+nahi\s+raha|nahi\s+khul\s+raha|open\s+nahi\s+ho\s+raha|not\s+opening|not\s+showing|missing|not\s+visible)\b",
                r"\b(?:cannot|cant|unable\s+to)\s+(?:open|access|watch|play|find)\s+(?:my\s+|the\s+)?(?:purchased\s+)?(?:course|module|lesson|video)\b",
            )
        ),
        negative_patterns=_compile_patterns(
            (r"\b(?:payment|transaction|txn)\s+(?:failed|pending|stuck)\b|\bpaisa\s+kat\s+gaya\b|\bamount\s+deducted\b|\bid\s+block(?:ed)?\b",)
        ),
    ),
    _RuleSpec(
        name="pricing_discounts_and_emi",
        intent="price_question",
        confidence=0.91,
        patterns=_compile_patterns(
            (
                r"\b(?:price|fees?|cost|charges?)\s+(?:kya\s+hai|kitna\s+hai|kitni\s+hai|what\s+is|of|for)\b",
                r"\b(?:what\s+is\s+(?:the\s+)?|how\s+much\s+(?:is|for)\s+)(?:the\s+)?(?:price|cost|fee|fees)\b",
                r"\bkitne\s+ka\s+hai\b",
                r"\b(?:student\s+)?discount\s+(?:code|coupon|milega|mil\s+sakta|hai\s+kya|available)\b",
                r"\b(?:is\s+there\s+any|any)\s+(?:discount|coupon)\s*(?:code)?\b",
                r"\bdiscount\s+(?:code|coupon)\b",
                r"\bemi\s+(?:option|available|hai\s+kya|facility)\b",
                r"\binstallment\b",
                r"\b(?:1499|249|fees?|amount|paise?)\s+ek\s+saath\s+dena\b",
                r"\b(?:itna|bahut|too|very)\s+(?:mehenga|expensive|costly)\b",
            )
        ),
    ),
    _RuleSpec(
        name="short_explicit_directives",
        intent="price_question",  # placeholder overwritten below per short pattern
        confidence=0.82,
        patterns=(),
    ),
)

_SHORT_SINGLE_INTENT_PATTERNS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    ("short_otp", "login_issue", re.compile(r"^(?:otp|login|password)\s*[?!.]*$")),
    ("short_price", "price_question", re.compile(r"^(?:price|fees?|cost|discount|emi)\s*[?!.]*$")),
    ("short_certificate", "certificate_not_received", re.compile(r"^certificate\s*[?!.]*$")),
    ("short_locked", "course_access", re.compile(r"^(?:module\s*\d*\s*)?locked\s*[?!.]*$")),
)


def classify_with_rules(message: str) -> RuleMatch | None:
    """Classify a support message using context-aware deterministic rules.

    Returns a RuleMatch when clear bilingual evidence matches with calibrated
    confidence, or None when the message is ambiguous and needs AI/fallback handling.
    """
    evidence = extract_intent_evidence(message)
    normalized = evidence.normalized_text
    if not normalized:
        return None

    stripped = _strip_conversational_wrappers(normalized)
    if stripped in {"stop", "stop messages", "stop messaging", "unsubscribe"}:
        return RuleMatch(
            intent="stop_messages",
            rule_name="stop_directive_standalone",
            confidence=0.95,
            matched_rules=("stop_directive_standalone",),
            evidence=evidence,
        )

    matched_rules: list[str] = []
    first_match: tuple[str, str, float] | None = None

    for rule in _RULES:
        if not rule.patterns:
            continue
        if any(neg.search(normalized) for neg in rule.negative_patterns):
            continue
        if any(pattern.search(normalized) for pattern in rule.patterns):
            if rule.intent not in ALLOWED_INTENTS_SET:
                raise ValueError(f"Rule {rule.name!r} returned invalid intent {rule.intent!r}")
            matched_rules.append(rule.name)
            if first_match is None:
                first_match = (rule.intent, rule.name, rule.confidence)

    if first_match is not None:
        intent, primary_rule, confidence = first_match
        return RuleMatch(
            intent=intent,
            rule_name=primary_rule,
            confidence=confidence,
            matched_rules=tuple(matched_rules),
            evidence=evidence,
        )

    for short_name, short_intent, short_pat in _SHORT_SINGLE_INTENT_PATTERNS:
        if short_pat.match(stripped):
            return RuleMatch(
                intent=short_intent,
                rule_name=short_name,
                confidence=0.82,
                matched_rules=(short_name,),
                evidence=evidence,
            )

    return None
