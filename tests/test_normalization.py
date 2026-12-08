"""Unit tests for Stage 1 conservative bilingual text normalization."""

from __future__ import annotations

from src.classification.normalization import collapse_repeated_chars, normalize_text


def test_typo_and_shorthand_aliases_normalized() -> None:
    assert normalize_text("paymet pending dikha rha hai, paisa kat gya") == (
        "payment pending dikha raha hai, paisa kat gaya"
    )
    assert normalize_text("refnd proces kya h? 2 din phle liya tha") == (
        "refund process kya hai? 2 din pehle liya tha"
    )
    assert normalize_text("certficate download link not wrking") == (
        "certificate download link not working"
    )
    assert normalize_text("studnt discunt milega kya?") == "student discount milega kya?"
    assert normalize_text("Bhai kisto me de sakte hain kya 1499?") == (
        "bhai installment me de sakte hain kya 1499?"
    )
    assert normalize_text("internshp dilwaoge kya course ke bad?") == (
        "internship dilwaoge kya course ke baad?"
    )
    assert normalize_text("pls unsubcribe my numbr") == "please unsubscribe my number"
    assert normalize_text("vedios load nhi ho rhi") == "videos load nahi ho rahi"


def test_repeated_chars_and_whitespace_collapsed_safely() -> None:
    assert collapse_repeated_chars("stoooop   pleaaase") == "stop   please"
    assert normalize_text("stoooop   pleaaase") == "stop please"
    assert normalize_text("  Helloooo   sir,\n  STOPPP!!  ") == "hello sir, stop!!"
    # Legitimate double letters stay intact
    assert normalize_text("module locked, cannot login after fee") == (
        "module locked, cannot login after fee"
    )


def test_negation_preserved_and_unknown_words_untouched() -> None:
    assert "not" in normalize_text("videos are not loading")
    assert "dont" in normalize_text("please don't ping me again")
    assert "nahi" in normalize_text("otp nhi aa rha")
    assert "mat" in normalize_text("mat bhejo message")
    # Unknown words must not be blindly altered
    assert normalize_text("xyzunknownword123 stays unchanged") == "xyzunknownword123 stays unchanged"


def test_original_message_not_mutated_and_word_boundaries_respected() -> None:
    original = "  Certficate   NOT wrking!!  "
    result = normalize_text(original)
    assert original == "  Certficate   NOT wrking!!  "
    assert result == "certificate not working!!"
    # 'ni' -> 'nahi' only on word boundary, never inside 'internship' or 'ani'
    assert "internship" in normalize_text("internship dilwaoge")
    assert "uninstall" in normalize_text("uninstall app")


import pytest

from src.classification.classifier import HybridClassifier
from src.classification.rules import classify_with_rules


def test_conservative_spelling_and_hinglish_aliases() -> None:
    """Typo and Hinglish transliteration aliases normalize consistently."""
    assert normalize_text("paymet pending dikha rha hai, paisa kat gya") == (
        "payment pending dikha raha hai, paisa kat gaya"
    )
    assert normalize_text("payemnt pymnt kyon nahi hua") == "payment payment kyun nahi hua"
    assert normalize_text("refnd proces kya h?") == "refund process kya hai?"
    assert normalize_text("certficate download link not wrking") == (
        "certificate download link not working"
    )
    assert normalize_text("kisto me de sakte hain kya") == "installment me de sakte hain kya"
    assert normalize_text("paise vapas ya waapis karo") == "paise wapas ya wapas karo"
    assert normalize_text("1499 ek sath ya eksath dena hai?") == (
        "1499 ek saath ya ek saath dena hai?"
    )
    assert normalize_text("payment atak gaya") == "payment stuck"
    assert normalize_text("course ke bad job milegi") == "course ke baad job milegi"
    assert normalize_text("pls unsubcribe my numbr") == "please unsubscribe my number"


def test_normal_words_are_not_incorrectly_rewritten() -> None:
    """Verify normal English and Hinglish vocabulary is never mangled by normalization."""
    clean_sentences = [
        "video stopped working during lesson",
        "normal student discount policy check",
        "internship and job placement guidance",
        "uninstall app after password update",
        "payment completed yesterday morning",
        "certificate download process working fine",
        "course module locked despite active access",
        "career support with python recordings",
        "waiting for afternoon help response",
    ]
    for sentence in clean_sentences:
        assert normalize_text(sentence) == sentence


def test_video_stopped_working_not_stop_messages() -> None:
    """Phrases with 'stopped' in playback failure must classify as course_access, not STOP."""
    for phrase in ("video stopped working", "audio stopped loading"):
        normalized = normalize_text(phrase)
        assert "stopped" in normalized
        decision = HybridClassifier().classify_decision(phrase)
        assert decision.intent == "course_access"
        assert decision.source == "rules"
        assert decision.needs_human_review is False


def test_anti_keyword_payment_certificate_and_job_contexts() -> None:
    """Single keywords alone must not hijack multi-context or benign messages."""
    classifier = HybridClassifier()

    # 'payment' in other-intent contexts
    locked_after_pay = classifier.classify_decision("module 3 locked even after payment")
    assert locked_after_pay.intent == "course_access"
    assert locked_after_pay.source == "rules"

    refund_for_pay = classifier.classify_decision("I want a refund for my payment")
    assert refund_for_pay.intent == "refund_request"
    assert refund_for_pay.source == "rules"

    benign_payment = classifier.classify_decision("payment completed, thanks")
    assert classify_with_rules("payment completed, thanks") is None
    assert benign_payment.source == "fallback"
    assert benign_payment.needs_human_review is True

    # 'certificate' in other-intent or benign contexts
    cert_then_job = classifier.classify_decision("after certificate will companies call me")
    assert cert_then_job.intent == "job_guarantee_question"
    assert cert_then_job.source == "rules"

    cert_in_refund = classifier.classify_decision(
        "refund needed even though I did not download certificate"
    )
    assert cert_in_refund.intent == "refund_request"
    assert cert_in_refund.source == "rules"

    price_with_cert = classifier.classify_decision("does the Rs 249 price include a certificate?")
    assert classify_with_rules("does the Rs 249 price include a certificate?") is None
    assert price_with_cert.source == "fallback"
    assert price_with_cert.needs_human_review is True

    # 'job' in non-guarantee contexts
    job_locked = classifier.classify_decision("I am doing a job, module 2 is locked")
    assert job_locked.intent == "course_access"
    assert job_locked.source == "rules"

    job_otp = classifier.classify_decision("I am working a night job so my OTP login failed")
    assert job_otp.intent == "login_issue"
    assert job_otp.needs_human_review is True

    day_job_recordings = classifier.classify_decision(
        "I have a day job, can I watch recordings at night?"
    )
    assert classify_with_rules("I have a day job, can I watch recordings at night?") is None
    assert day_job_recordings.source == "fallback"
    assert day_job_recordings.needs_human_review is True


DIFFICULT_PHRASE_CASES = [
    # PAYMENT (5)
    ("paymet pending dikha rha hai, paisa kat gya", "payment_failed", "rules", False),
    ("paisa cut hua but access nahi mila", "payment_failed", "rules", False),
    ("payment atak gaya", "payment_failed", "rules", False),
    ("UPI se paise kat gaye", "payment_failed", "rules", False),
    ("I paid yesterday and still waiting for help", "payment_failed", "fallback", True),
    # REFUND (5)
    ("refnd proces kya h?", "refund_request", "rules", False),
    ("refund chahiye", "refund_request", "rules", False),
    ("paise wapas karo", "refund_request", "rules", False),
    ("money back chahiye", "refund_request", "rules", False),
    ("galti se course le liya", "refund_request", "rules", False),
    # CERTIFICATE (4)
    ("certficate download link not wrking", "certificate_not_received", "rules", False),
    ("certificate nahi aaya", "certificate_not_received", "rules", False),
    ("test pass kiya certificate kab milega", "certificate_not_received", "rules", False),
    ("certificate pe name spelling galat hai", "certificate_not_received", "rules", False),
    # LOGIN (5)
    ("logn nahi ho raha", "login_issue", "rules", False),
    ("otp nhi aa rha", "login_issue", "rules", False),
    ("new phone pe account khul nahi raha", "login_issue", "rules", False),
    ("user invalid bol raha", "login_issue", "rules", False),
    ("password reset nahi ho raha", "login_issue", "rules", False),
    # COURSE ACCESS (4)
    ("vedios load nhi ho rhi", "course_access", "rules", False),
    ("module locked hai", "course_access", "rules", False),
    ("course open nahi ho raha", "course_access", "rules", False),
    ("lesson play nahi ho raha", "course_access", "rules", False),
    # PRICE (5)
    ("studnt discunt milega kya", "price_question", "rules", False),
    ("kisto me de sakte hain kya", "price_question", "rules", False),
    ("EMI available hai?", "price_question", "rules", False),
    ("price kitna hai?", "price_question", "rules", False),
    ("1499 ek saath dena hai?", "price_question", "rules", False),
    # JOB GUARANTEE (4)
    ("internshp dilwaoge kya", "job_guarantee_question", "rules", False),
    ("course ke bad job milegi?", "job_guarantee_question", "rules", False),
    ("companies call karengi?", "job_guarantee_question", "rules", False),
    ("career me kya milega?", "job_guarantee_question", "rules", False),
    # STOP (5)
    ("pls unsubcribe my numbr", "stop_messages", "rules", False),
    ("mat bhejo message", "stop_messages", "rules", False),
    ("please don't ping me on whatsapp again", "stop_messages", "rules", False),
    ("number hata do", "stop_messages", "rules", False),
    ("message band karo", "stop_messages", "rules", False),
]


@pytest.mark.parametrize(
    ("message", "expected_intent", "expected_source", "expected_review"),
    DIFFICULT_PHRASE_CASES,
)
def test_all_37_difficult_phrases_regression(
    message: str,
    expected_intent: str,
    expected_source: str,
    expected_review: bool,
) -> None:
    """Verify every difficult English/Hinglish phrase hits the expected intent cleanly."""
    decision = HybridClassifier().classify_decision(message)
    assert decision.intent == expected_intent
    assert decision.source == expected_source
    assert decision.needs_human_review is expected_review
