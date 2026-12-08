"""Stage 5 regression tests for normalization, evidence, precedence, confidence, and fallback."""

from __future__ import annotations

from typing import Any

import pytest

from src.classification.ai_classifier import (
    GeminiAPIError,
    GeminiClassifier,
    GeminiUnavailableError,
    InvalidIntentLabelError,
)
from src.classification.classifier import (
    RULES_CONFIDENCE_THRESHOLD,
    ClassificationDecision,
    HybridClassifier,
)
from src.classification.evidence import extract_intent_evidence
from src.config.settings import ALLOWED_INTENTS_SET
from src.main import run_classification_pipeline


@pytest.mark.parametrize(
    ("eval_id", "message", "expected_intent", "expected_source", "expected_review"),
    [
        ("IE_05", "I paid yesterday and still waiting for help", "payment_failed", "fallback", True),
        ("IE_08", "refnd proces kya h? 2 din phle liya tha", "refund_request", "rules", False),
        ("IE_13", "certficate download link not wrking", "certificate_not_received", "rules", False),
        ("IE_20", "new phone pe account khul nahi raha, user invalid bol raha", "login_issue", "rules", False),
        ("IE_28", "studnt discunt milega kya?", "price_question", "rules", False),
        ("IE_30", "Bhai kisto me de sakte hain kya 1499?", "price_question", "rules", False),
        ("IE_33", "internshp dilwaoge kya course ke bad?", "job_guarantee_question", "rules", False),
        ("IE_35", "Kya milega course ke baad career me?", "job_guarantee_question", "rules", False),
        ("IE_38", "pls unsubcribe my numbr", "stop_messages", "rules", False),
        ("IE_40", "please don't ping me on whatsapp again", "stop_messages", "rules", False),
    ],
)
def test_all_ten_known_misclassifications_resolved(
    eval_id: str,
    message: str,
    expected_intent: str,
    expected_source: str,
    expected_review: bool,
) -> None:
    classifier = HybridClassifier(ai_classifier=None, raise_on_ai_error=False)
    decision = classifier.classify_decision(message, message_id=eval_id)

    assert isinstance(decision, ClassificationDecision)
    assert decision.intent == expected_intent
    assert decision.source == expected_source
    assert decision.needs_human_review is expected_review
    assert decision.reason


def test_misspellings_and_hinglish_shorthand() -> None:
    classifier = HybridClassifier()
    cases = [
        ("pyment pending dikha rha h", "payment_failed"),
        ("certifcate pdf nhi aaya", "certificate_not_received"),
        ("pasword reset nhi ho rha", "login_issue"),
        ("100% placment guarante h kya?", "job_guarantee_question"),
        ("vedios load nhi ho rhi", "course_access"),
        ("discont code milega?", "price_question"),
    ]
    for msg, expected in cases:
        decision = classifier.classify_decision(msg)
        assert decision.intent == expected
        assert decision.source == "rules"
        assert decision.confidence >= RULES_CONFIDENCE_THRESHOLD


def test_negation_and_stop_word_false_positives() -> None:
    classifier = HybridClassifier()

    assert classifier.classify_decision("videos stopped loading on lesson 2").source != "rules" or (
        classifier.classify_decision("videos stopped loading on lesson 2").intent != "stop_messages"
    )
    assert classifier.classify_decision("don't stop my course access").intent != "stop_messages"
    assert classifier.classify_decision("stopping by to ask a question").intent != "stop_messages"

    # Negation in opt-out and playback must preserve meaning
    assert classifier.classify_decision("please don't ping me on whatsapp again").intent == "stop_messages"
    assert classifier.classify_decision("videos are not loading").intent == "course_access"
    assert classifier.classify_decision("otp nhi aa rha").intent == "login_issue"


def test_precedence_boundaries_across_overlapping_intents() -> None:
    classifier = HybridClassifier()

    # Payment vs Course Access
    assert classifier.classify_decision("Money debited but course not accessible").intent == "payment_failed"
    assert classifier.classify_decision("Module locked even after successful payment").intent == "course_access"
    assert classifier.classify_decision("Payment pending").intent == "payment_failed"

    # Refund vs Payment Failed
    assert classifier.classify_decision("Want my money back").intent == "refund_request"
    assert classifier.classify_decision("bought by mistake, payment done, need refund").intent == "refund_request"

    # Certificate vs Job Guarantee
    assert classifier.classify_decision("After certificate will companies call me?").intent == "job_guarantee_question"
    assert classifier.classify_decision("Certificate name correction").intent == "certificate_not_received"

    # Login vs Course Access
    assert classifier.classify_decision("new phone pe account khul nahi raha, user invalid bol raha").intent == "login_issue"
    assert classifier.classify_decision("sir course khul nahi raha app me").intent == "course_access"

    # EMI vs Price
    assert classifier.classify_decision("Bhai kisto me de sakte hain kya 1499?").intent == "price_question"
    assert classifier.classify_decision("EMI option hai kya 1499 wale course pe").intent == "price_question"


@pytest.mark.parametrize(
    ("msg", "expected"),
    [
        ("STOP", "stop_messages"),
        ("refund?", "refund_request"),
        ("otp?", "login_issue"),
        ("price?", "price_question"),
        ("certificate?", "certificate_not_received"),
        ("locked", "course_access"),
    ],
)
def test_single_word_messages(msg: str, expected: str) -> None:
    decision = HybridClassifier().classify_decision(msg)
    assert decision.intent == expected
    assert decision.source == "rules"
    assert decision.confidence >= RULES_CONFIDENCE_THRESHOLD


def test_ambiguous_and_unknown_messages_not_unconditionally_course_access() -> None:
    offline = HybridClassifier(ai_classifier=None, raise_on_ai_error=False)

    unknown_question = offline.classify_decision("Hello, can someone check this?")
    assert unknown_question.intent in ALLOWED_INTENTS_SET
    assert unknown_question.intent != "course_access"
    assert unknown_question.source == "fallback"
    assert unknown_question.confidence < RULES_CONFIDENCE_THRESHOLD
    assert unknown_question.needs_human_review is True

    unknown_statement = offline.classify_decision("Good morning team")
    assert unknown_statement.intent in ALLOWED_INTENTS_SET
    assert unknown_statement.intent != "course_access"
    assert unknown_statement.source == "fallback"
    assert unknown_statement.needs_human_review is True

    ambiguous_app = offline.classify_decision("Sir app me kuch dikh nahi raha, problem ho raha hai")
    assert ambiguous_app.intent == "course_access"
    assert ambiguous_app.source == "fallback"
    assert ambiguous_app.needs_human_review is True
    assert ambiguous_app.evidence


def test_evidence_extraction_captures_domain_clues_and_negatives() -> None:
    ev = extract_intent_evidence("module 3 locked even after payment")
    assert "locked" in ev.course_and_module_clues
    assert "even_after_payment" in ev.negative_phrases["payment_failed"]
    assert ev.provisional_scores["course_access"] > ev.provisional_scores["payment_failed"]


def test_gemini_unavailable_invalid_label_and_api_failure_decisions() -> None:
    # Unavailable in strict mode
    strict_unavail = HybridClassifier(ai_classifier=GeminiClassifier(api_key=None), raise_on_ai_error=True)
    with pytest.raises(GeminiUnavailableError):
        strict_unavail.classify_decision("Need help please")

    # Invalid label in fallback & strict mode
    def invalid_transport(
        url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float
    ) -> dict[str, Any]:
        return {"candidates": [{"content": {"parts": [{"text": '{"intent": "bad_label"}'}]}}]}

    ai_bad = GeminiClassifier(api_key="key", transport=invalid_transport)
    bad_decision = HybridClassifier(ai_classifier=ai_bad).classify_decision("Need help please")
    assert bad_decision.source == "fallback"
    assert bad_decision.status == "invalid_ai_label"
    assert bad_decision.needs_human_review is True
    assert bad_decision.intent in ALLOWED_INTENTS_SET

    with pytest.raises(InvalidIntentLabelError):
        HybridClassifier(ai_classifier=ai_bad, raise_on_ai_error=True).classify_decision(
            "Need help please"
        )

    # API failure in fallback & strict mode
    def err_transport(
        url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float
    ) -> dict[str, Any]:
        raise GeminiAPIError("503 Unavailable")

    ai_err = GeminiClassifier(api_key="key", transport=err_transport)
    err_decision = HybridClassifier(ai_classifier=ai_err).classify_decision("Need help please")
    assert err_decision.source == "fallback"
    assert err_decision.status == "gemini_error"
    assert err_decision.needs_human_review is True

    with pytest.raises(GeminiAPIError):
        HybridClassifier(ai_classifier=ai_err, raise_on_ai_error=True).classify_decision(
            "Need help please"
        )


def test_200_message_classification_audit_csv_generated(tmp_path: Path) -> None:
    import csv

    cls_csv = tmp_path / "classifications.csv"
    audit_csv = tmp_path / "classification_audit_200.csv"
    results = run_classification_pipeline(
        output_csv_path=cls_csv,
        audit_csv_path=audit_csv,
        enable_ai_fallback=False,
        strict_ai=True,
    )
    assert len(results) == 200
    assert audit_csv.is_file()

    with audit_csv.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == [
            "message_id",
            "intent",
            "confidence",
            "source",
            "needs_human_review",
            "matched_rules",
            "evidence",
        ]
        rows = list(reader)
    assert len(rows) == 200
    assert all(row["intent"] in ALLOWED_INTENTS_SET for row in rows)
    assert all(float(row["confidence"]) >= RULES_CONFIDENCE_THRESHOLD for row in rows)
    assert all(row["source"] == "rules" for row in rows)
    assert all(row["needs_human_review"] == "false" for row in rows)
