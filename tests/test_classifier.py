"""Pytest suite for Phase 3 hybrid support message classification engine."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

import pytest

from src.classification.ai_classifier import (
    GeminiAPIError,
    GeminiClassifier,
    GeminiUnavailableError,
    InvalidIntentLabelError,
    validate_intent,
)
from src.classification.classifier import HybridClassifier
from src.classification.rules import classify_with_rules
from src.config.settings import ALLOWED_INTENTS, ALLOWED_INTENTS_SET, Settings, get_settings
from src.main import run_classification_pipeline
from src.processing.csv_reader import CSVValidationError, SupportMessage, read_support_messages


@pytest.mark.parametrize(
    ("message", "expected_intent"),
    [
        ("payment failed but money debited from my account", "payment_failed"),
        ("bought by mistake yesterday, need refund", "refund_request"),
        ("my certificate pdf never came after the final test", "certificate_not_received"),
        ("forgot password, no reset email", "login_issue"),
        ("videos are not loading", "course_access"),
        ("is there any discount code", "price_question"),
        ("do you give placement guarantee", "job_guarantee_question"),
        ("unsubscribe me", "stop_messages"),
    ],
)
def test_all_eight_intents_english(message: str, expected_intent: str) -> None:
    classifier = HybridClassifier()
    result = classifier.classify_message(message, message_id="T_EN")
    assert result.intent == expected_intent
    assert result.source == "rules"
    assert result.status == "classified"


@pytest.mark.parametrize(
    ("message", "expected_intent"),
    [
        ("UPI se pay kiya, amount deducted, access nahi mila", "payment_failed"),
        ("sir paisa kat gaya but course nahi khula asap", "payment_failed"),
        ("refund process kya hai? 3 din pehle liya tha", "refund_request"),
        ("refund chahiye please, galti se buy ho gaya", "refund_request"),
        ("Test pass kiya, certificate kab milega?", "certificate_not_received"),
        ("completed course but certificate nahi aaya pls", "certificate_not_received"),
        ("OTP nahi aa raha login ke liye", "login_issue"),
        ("app me login karte hi logout ho jata hai", "login_issue"),
        ("course khul nahi raha app me", "course_access"),
        ("price kya hai spoken english ka", "price_question"),
        ("student discount milega?", "price_question"),
        ("EMI option hai kya 1499 wale course pe", "price_question"),
        ("Data Analytics course itna mehenga kyun hai?", "price_question"),
        ("100% job guarantee hai na?", "job_guarantee_question"),
        ("internship dilwaoge kya course ke baad", "job_guarantee_question"),
        ("course ke baad job milegi kya?", "job_guarantee_question"),
        ("mat bhejo message baar baar", "stop_messages"),
    ],
)
def test_hinglish_and_mixed_language_messages(message: str, expected_intent: str) -> None:
    classifier = HybridClassifier()
    result = classifier.classify_message(message, message_id="T_HINGLISH")
    assert result.intent == expected_intent
    assert result.source == "rules"


@pytest.mark.parametrize(
    ("message", "expected_intent"),
    [
        ("Hello sir, STOP thanks", "stop_messages"),
        ("Urgent!! STOP ?", "stop_messages"),
        ("bhai stop pls", "stop_messages"),
        ("remove my number !!", "stop_messages"),
        ("Pls reply Please cancel my order and return my money !!", "refund_request"),
        ("Bhai I paid 249 but it shows payment pending !!", "payment_failed"),
        ("Transaction failed twice, amount gone. help !!", "payment_failed"),
        ("Hi, cannot login, says user not found ?", "login_issue"),
        ("Please help. Login loop on my phone, please fix", "login_issue"),
        ("Hello sir, audio missing in lesson 4 !!", "course_access"),
        ("Please help. where do I find my purchased course pls", "course_access"),
        ("Urgent!! certificate download link not working", "certificate_not_received"),
    ],
)
def test_mixed_wrappers_and_precedence(message: str, expected_intent: str) -> None:
    classifier = HybridClassifier()
    result = classifier.classify_message(message, message_id="T_MIX")
    assert result.intent == expected_intent
    assert result.intent in ALLOWED_INTENTS_SET


def test_payment_vs_course_access_ambiguity() -> None:
    classifier = HybridClassifier()

    locked_after_payment = classifier.classify_message(
        "Hello sir, module 3 locked even after payment? thanks",
        message_id="AMB_1",
    )
    assert locked_after_payment.intent == "course_access"

    debited_no_access = classifier.classify_message(
        "UPI se pay kiya, amount deducted, access nahi mila",
        message_id="AMB_2",
    )
    assert debited_no_access.intent == "payment_failed"

    paid_pending = classifier.classify_message(
        "I paid 249 but it shows payment pending",
        message_id="AMB_3",
    )
    assert paid_pending.intent == "payment_failed"


def test_certificate_vs_job_guarantee_precedence() -> None:
    classifier = HybridClassifier()
    result = classifier.classify_message(
        "Please help. after certificate will companies call me ?",
        message_id="AMB_CERT_JOB",
    )
    assert result.intent == "job_guarantee_question"


def test_stop_word_does_not_false_trigger_inside_other_sentences() -> None:
    match = classify_with_rules("videos stopped loading on lesson 2")
    assert match is None or match.intent != "stop_messages"


def test_empty_message_rejected_by_classifier_and_csv_reader(tmp_path: Path) -> None:
    classifier = HybridClassifier()
    with pytest.raises(ValueError, match="empty"):
        classifier.classify_message("   ", message_id="EMPTY_1")

    csv_path = tmp_path / "empty_msg.csv"
    csv_path.write_text(
        "message_id,received_at,message\nM001,2026-11-10 09:55,   \n",
        encoding="utf-8",
    )
    with pytest.raises(CSVValidationError, match="empty message text"):
        read_support_messages(csv_path, expected_count=None)


def test_duplicate_ids_rejected(tmp_path: Path) -> None:
    csv_path = tmp_path / "dup_ids.csv"
    csv_path.write_text(
        "message_id,received_at,message\n"
        "M001,2026-11-10 09:55,STOP\n"
        "M001,2026-11-10 09:56,unsubscribe me\n",
        encoding="utf-8",
    )
    with pytest.raises(CSVValidationError, match="Duplicate message_id"):
        read_support_messages(csv_path, expected_count=None)


def test_csv_validation_missing_columns_and_wrong_count(tmp_path: Path) -> None:
    missing_col_csv = tmp_path / "bad_cols.csv"
    missing_col_csv.write_text("message_id,message\nM001,STOP\n", encoding="utf-8")
    with pytest.raises(CSVValidationError, match="missing required columns"):
        read_support_messages(missing_col_csv, expected_count=None)

    wrong_count_csv = tmp_path / "wrong_count.csv"
    wrong_count_csv.write_text(
        "message_id,received_at,message\nM001,2026-11-10 09:55,STOP\n",
        encoding="utf-8",
    )
    with pytest.raises(CSVValidationError, match="Expected exactly 200"):
        read_support_messages(wrong_count_csv, expected_count=200)

    with pytest.raises(FileNotFoundError):
        read_support_messages(tmp_path / "does_not_exist.csv")


def test_csv_preserves_original_text_and_id(tmp_path: Path) -> None:
    csv_path = tmp_path / "preserve.csv"
    csv_path.write_text(
        'message_id,received_at,message\nM999,2026-11-10 09:55,"  Hello sir, STOP  "\n',
        encoding="utf-8",
    )
    rows = read_support_messages(csv_path, expected_count=None)
    assert rows == [
        SupportMessage(
            message_id="M999",
            received_at="2026-11-10 09:55",
            message="  Hello sir, STOP  ",
        )
    ]


def test_unknown_or_invalid_ai_labels_rejected() -> None:
    with pytest.raises(InvalidIntentLabelError):
        validate_intent("billing_issue")
    with pytest.raises(InvalidIntentLabelError):
        validate_intent("")

    def bad_label_transport(
        url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float
    ) -> dict[str, Any]:
        return {"candidates": [{"content": {"parts": [{"text": '{"intent": "unknown_intent"}'}]}}]}

    ai = GeminiClassifier(api_key="test-key", transport=bad_label_transport)
    with pytest.raises(InvalidIntentLabelError):
        ai.classify("Can you help me please?")

    hybrid_fallback = HybridClassifier(ai_classifier=ai, raise_on_ai_error=False)
    result = hybrid_fallback.classify_message("Can you help me please?", message_id="AMB_BAD")
    assert result.source == "fallback"
    assert result.status == "invalid_ai_label"
    assert result.intent in ALLOWED_INTENTS_SET
    assert result.error is not None

    hybrid_strict = HybridClassifier(ai_classifier=ai, raise_on_ai_error=True)
    with pytest.raises(InvalidIntentLabelError):
        hybrid_strict.classify_message("Can you help me please?", message_id="AMB_BAD")


def test_gemini_api_errors_and_unavailable_handled_explicitly() -> None:
    def failing_transport(
        url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float
    ) -> dict[str, Any]:
        raise GeminiAPIError("Gemini API HTTP error 503: Service Unavailable")

    ai_failing = GeminiClassifier(api_key="test-key", transport=failing_transport)
    with pytest.raises(GeminiAPIError):
        ai_failing.classify("Need assistance with my account")

    hybrid_fallback = HybridClassifier(ai_classifier=ai_failing, raise_on_ai_error=False)
    res_err = hybrid_fallback.classify_message("Need assistance with my account", message_id="ERR_1")
    assert res_err.source == "fallback"
    assert res_err.status == "gemini_error"
    assert res_err.intent in ALLOWED_INTENTS_SET
    assert "503" in (res_err.error or "")

    hybrid_strict = HybridClassifier(ai_classifier=ai_failing, raise_on_ai_error=True)
    with pytest.raises(GeminiAPIError):
        hybrid_strict.classify_message("Need assistance with my account", message_id="ERR_1")

    ai_no_key = GeminiClassifier(api_key=None)
    hybrid_no_key = HybridClassifier(ai_classifier=ai_no_key, raise_on_ai_error=False)
    res_unavail = hybrid_no_key.classify_message(
        "Need assistance with my account", message_id="UNAVAIL_1"
    )
    assert res_unavail.source == "fallback"
    assert res_unavail.status == "gemini_unavailable"
    assert res_unavail.intent in ALLOWED_INTENTS_SET


def test_gemini_called_only_for_ambiguous_messages() -> None:
    calls: list[str] = []

    def tracking_transport(
        url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float
    ) -> dict[str, Any]:
        assert headers.get("x-goog-api-key") == "secret-test-key"
        assert "secret-test-key" not in url
        text = payload["contents"][0]["parts"][0]["text"]
        calls.append(text)
        return {"candidates": [{"content": {"parts": [{"text": '{"intent": "course_access"}'}]}}]}

    ai = GeminiClassifier(api_key="secret-test-key", transport=tracking_transport)
    classifier = HybridClassifier(ai_classifier=ai)

    rule_res = classifier.classify_message("OTP nahi aa raha login ke liye", message_id="R1")
    assert rule_res.intent == "login_issue"
    assert rule_res.source == "rules"
    assert calls == []

    ai_res = classifier.classify_message("Sir something feels off in my account", message_id="A1")
    assert ai_res.intent == "course_access"
    assert ai_res.source == "gemini"
    assert ai_res.status == "classified"
    assert len(calls) == 1


def test_settings_never_exposes_api_key_in_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "super-secret-value-123")
    settings = get_settings(env_path=None)
    assert settings.has_gemini_api_key is True
    assert "super-secret-value-123" not in repr(settings)
    assert isinstance(settings, Settings)


def test_full_200_dataset_pipeline(tmp_path: Path) -> None:
    output_csv = tmp_path / "classifications.csv"
    results = run_classification_pipeline(
        output_csv_path=output_csv,
        enable_ai_fallback=False,
        strict_ai=True,
    )

    assert len(results) == 200
    assert all(r.source == "rules" for r in results)
    assert all(r.status == "classified" for r in results)
    assert all(r.intent in ALLOWED_INTENTS_SET for r in results)

    # All 8 intents should be represented across the 200 messages
    assert {r.intent for r in results} == set(ALLOWED_INTENTS)

    with output_csv.open("r", encoding="utf-8", newline="") as handle:
        output_rows = list(csv.DictReader(handle))

    with Path("data/input/support_messages_200.csv").open(
        "r", encoding="utf-8", newline=""
    ) as handle:
        input_rows = list(csv.DictReader(handle))

    assert len(output_rows) == 200
    assert [row["message_id"] for row in output_rows] == [row["message_id"] for row in input_rows]
    assert all(set(row.keys()) == {"message_id", "intent"} for row in output_rows)


import logging
from src.export.exporter import export_beep_submission_csv


def test_completely_unknown_messages_never_default_to_course_access() -> None:
    """Unknown messages receive low-confidence uncalibrated fallback with human-review flag."""
    offline = HybridClassifier(ai_classifier=None, raise_on_ai_error=False)

    unknown_stmt = offline.classify_decision("Good afternoon support desk", message_id="UNK_1")
    assert unknown_stmt.intent in ALLOWED_INTENTS_SET
    assert unknown_stmt.intent != "course_access"
    assert unknown_stmt.source == "fallback"
    assert unknown_stmt.needs_human_review is True
    assert unknown_stmt.confidence < 0.30
    assert unknown_stmt.confidence_type == "uncalibrated_structural_cue"
    assert "uncalibrated" in unknown_stmt.reason.lower()
    assert "human review" in unknown_stmt.reason.lower()

    stmt_result = unknown_stmt.to_result("UNK_1")
    assert stmt_result.intent == unknown_stmt.intent
    assert stmt_result.needs_human_review is True
    assert stmt_result.confidence == unknown_stmt.confidence
    assert stmt_result.confidence_type == "uncalibrated_structural_cue"
    assert stmt_result.reason == unknown_stmt.reason

    unknown_q = offline.classify_decision("Hello, could someone assist me?", message_id="UNK_2")
    assert unknown_q.intent in ALLOWED_INTENTS_SET
    assert unknown_q.intent != "course_access"
    assert unknown_q.source == "fallback"
    assert unknown_q.needs_human_review is True
    assert unknown_q.confidence_type == "uncalibrated_structural_cue"


def test_weak_evidence_and_multiple_competing_intents_fallback() -> None:
    """Weak single clues and tied multi-intent clues stay low-confidence with review required."""
    offline = HybridClassifier(ai_classifier=None, raise_on_ai_error=False)

    weak = offline.classify_decision("payment completed, thanks", message_id="WEAK_1")
    assert weak.source == "fallback"
    assert weak.needs_human_review is True
    assert 0.30 < weak.confidence < 0.75
    assert weak.confidence_type == "calibrated_evidence"
    assert weak.evidence
    assert "human review" in weak.reason.lower()

    competing_tie = offline.classify_decision("price certificate", message_id="TIE_1")
    assert competing_tie.intent in ALLOWED_INTENTS_SET
    assert competing_tie.source == "fallback"
    assert competing_tie.needs_human_review is True
    assert competing_tie.confidence <= 0.45
    assert competing_tie.confidence_type == "calibrated_tie"
    assert "tied" in competing_tie.reason.lower()
    assert "certificate_not_received" in competing_tie.reason
    assert "price_question" in competing_tie.reason

    competing_weighted = offline.classify_decision("certificate job", message_id="COMP_1")
    assert competing_weighted.intent == "job_guarantee_question"
    assert competing_weighted.source == "fallback"
    assert competing_weighted.needs_human_review is True
    assert competing_weighted.confidence_type == "calibrated_evidence"


def test_gemini_unavailable_and_disabled_pipeline_does_not_crash(tmp_path: Path) -> None:
    """Missing Gemini key or disabled AI fallback leaves pipeline functional with review flags."""
    input_csv = tmp_path / "mini_input.csv"
    input_csv.write_text(
        "message_id,received_at,message\n"
        "M001,2026-11-10 09:00,Can someone look into my account?\n"
        "M002,2026-11-10 09:05,STOP\n",
        encoding="utf-8",
    )
    out_csv = tmp_path / "cls.csv"
    audit_csv = tmp_path / "audit.csv"
    results = run_classification_pipeline(
        input_csv_path=input_csv,
        output_csv_path=out_csv,
        audit_csv_path=audit_csv,
        expected_count=2,
        enable_ai_fallback=True,
        strict_ai=False,
        ai_classifier=GeminiClassifier(api_key=None, enabled=True),
    )
    assert len(results) == 2
    assert results[0].source == "fallback"
    assert results[0].status == "gemini_unavailable"
    assert results[0].needs_human_review is True
    assert results[0].intent in ALLOWED_INTENTS_SET
    assert results[1].source == "rules"
    assert results[1].intent == "stop_messages"
    assert results[1].needs_human_review is False


def test_gemini_invalid_response_rejected_and_secrets_never_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Invalid AI labels and transport errors redact secrets/PII in logs and error fields."""
    caplog.set_level(logging.DEBUG)
    fake_api_key = "AIzaSyFakeLeakedKey1234567890"
    customer_email = "student.private@example.com"
    customer_phone = "9876543210"

    def leaking_invalid_transport(
        url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float
    ) -> dict[str, Any]:
        return {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"text": f"billing_issue for {customer_email} phone {customer_phone}"}
                        ]
                    }
                }
            ]
        }

    ai_bad = GeminiClassifier(api_key=fake_api_key, transport=leaking_invalid_transport)
    bad_res = HybridClassifier(ai_classifier=ai_bad).classify_message(
        f"Need help please {customer_email} {customer_phone}",
        message_id="BAD_PII",
    )
    assert bad_res.source == "fallback"
    assert bad_res.status == "invalid_ai_label"
    assert bad_res.needs_human_review is True
    assert bad_res.intent in ALLOWED_INTENTS_SET
    assert customer_email not in (bad_res.error or "")
    assert customer_phone not in (bad_res.error or "")
    assert customer_email not in caplog.text
    assert customer_phone not in caplog.text

    def leaking_api_err_transport(
        url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float
    ) -> dict[str, Any]:
        raise GeminiAPIError(
            f"HTTP 502 calling ?key={fake_api_key} for {customer_email} ({customer_phone})"
        )

    ai_err = GeminiClassifier(api_key=fake_api_key, transport=leaking_api_err_transport)
    err_res = HybridClassifier(ai_classifier=ai_err).classify_message(
        "Unclear general inquiry",
        message_id="ERR_SEC",
    )
    assert err_res.source == "fallback"
    assert err_res.status == "gemini_error"
    assert err_res.needs_human_review is True
    assert err_res.intent in ALLOWED_INTENTS_SET
    assert fake_api_key not in (err_res.error or "")
    assert customer_email not in (err_res.error or "")
    assert customer_phone not in (err_res.error or "")
    assert fake_api_key not in caplog.text
    assert customer_email not in caplog.text
    assert customer_phone not in caplog.text


def test_successful_gemini_only_for_unresolved_and_official_beep_stays_valid(
    tmp_path: Path,
) -> None:
    """Gemini resolves unresolved cases while Beep submission stays 3 columns with valid intents."""
    calls: list[str] = []

    def selective_transport(
        url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float
    ) -> dict[str, Any]:
        calls.append(payload["contents"][0]["parts"][0]["text"])
        return {
            "candidates": [
                {"content": {"parts": [{"text": '{"intent": "price_question"}'}]}}
            ]
        }

    ai = GeminiClassifier(api_key="test-key", transport=selective_transport)
    clf = HybridClassifier(ai_classifier=ai)

    resolved_rule = clf.classify_decision("payment failed but money debited", message_id="OK_R")
    assert resolved_rule.source == "rules"
    assert resolved_rule.intent == "payment_failed"
    assert resolved_rule.needs_human_review is False
    assert calls == []

    unresolved_ai = clf.classify_decision("Curious about the upcoming cohort details", message_id="OK_AI")
    assert len(calls) == 1
    assert unresolved_ai.source == "gemini"
    assert unresolved_ai.intent == "price_question"
    assert unresolved_ai.confidence_type == "ai_fallback"
    assert unresolved_ai.needs_human_review is False

    # Verify official Beep CSV output stays strictly 3 columns with valid intents only.
    beep_csv = tmp_path / "beep_submission.csv"
    export_beep_submission_csv(output_path=beep_csv)
    with beep_csv.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == ["message_id", "intent", "draft_reply"]
        rows = list(reader)
    assert len(rows) == 200
    assert all(row["intent"] in ALLOWED_INTENTS_SET for row in rows)


def test_gemini_model_single_source_of_truth_and_payload_compatibility(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify gemini-3.5-flash-lite is unified across config files, settings, and REST payloads."""
    import json
    from src.config.settings import DEFAULT_GEMINI_MODEL

    assert DEFAULT_GEMINI_MODEL == "gemini-3.5-flash-lite"

    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    settings = get_settings(env_path=None)
    assert settings.gemini_model == "gemini-3.5-flash-lite"

    pricing_data = json.loads(
        Path("src/config/gemini_pricing.json").read_text(encoding="utf-8")
    )
    assert pricing_data["default_model"] == DEFAULT_GEMINI_MODEL
    assert DEFAULT_GEMINI_MODEL in pricing_data["models"]

    env_example = Path(".env.example").read_text(encoding="utf-8")
    assert "GEMINI_MODEL=gemini-3.5-flash-lite" in env_example

    captured: dict[str, Any] = {}

    def inspecting_transport(
        url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float
    ) -> dict[str, Any]:
        captured["url"] = url
        captured["payload"] = payload
        captured["headers"] = headers
        return {"candidates": [{"content": {"parts": [{"text": '{"intent": "login_issue"}'}]}}]}

    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyMockModelCheckKey123456")
    ai = GeminiClassifier.from_settings(get_settings(env_path=None), transport=inspecting_transport)
    assert ai.model == "gemini-3.5-flash-lite"

    intent = ai.classify("Can you check my account status?")
    assert intent == "login_issue"
    assert (
        captured["url"]
        == "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent"
    )
    assert captured["headers"].get("x-goog-api-key") == "AIzaSyMockModelCheckKey123456"
    assert "AIzaSy" not in captured["url"]
    assert "systemInstruction" in captured["payload"]
    assert captured["payload"]["contents"][0]["role"] == "user"
    assert captured["payload"]["generationConfig"] == {
        "temperature": 0.0,
        "maxOutputTokens": 128,
        "responseMimeType": "application/json",
    }

    monkeypatch.setenv("GEMINI_MODEL", "gemini-2.5-flash")
    assert get_settings(env_path=None).gemini_model == "gemini-2.5-flash"
