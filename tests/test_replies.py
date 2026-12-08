"""Pytest suite for Phase 4 policy-controlled support reply generation."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from src.config.settings import ALLOWED_INTENTS_SET
from src.processing.csv_reader import SupportMessage
from src.replies.policy_validator import PolicyValidationError, count_words, validate_reply
from src.replies.reply_generator import (
    SELECTED_MESSAGE_IDS,
    ReplyInputError,
    SupportReplyGenerator,
    detect_language,
    read_classifications_csv,
    run_reply_generation_pipeline,
)


@pytest.mark.parametrize(
    ("intent", "customer_message", "expected_lang"),
    [
        ("payment_failed", "Transaction failed twice, amount gone. help !!", "english"),
        ("refund_request", "bought by mistake yesterday, need refund", "english"),
        ("certificate_not_received", "my certificate pdf never came after the final test", "english"),
        ("login_issue", "forgot password, no reset email", "english"),
        ("course_access", "Pls reply module 3 locked even after payment? asap", "english"),
        ("price_question", "is there any discount code", "english"),
        ("job_guarantee_question", "do you give placement guarantee", "english"),
        ("stop_messages", "unsubscribe me", "english"),
    ],
)
def test_all_eight_intents_english_responses(
    intent: str, customer_message: str, expected_lang: str
) -> None:
    generator = SupportReplyGenerator()
    record = generator.generate_reply(
        message_id="T_EN",
        intent=intent,
        customer_message=customer_message,
    )
    assert record.language == expected_lang
    assert 0 < count_words(record.draft_reply) <= 59
    assert validate_reply(
        message_id=record.message_id,
        intent=record.intent,
        draft_reply=record.draft_reply,
        customer_message=customer_message,
    ).is_valid


@pytest.mark.parametrize(
    ("intent", "customer_message", "expected_lang"),
    [
        ("payment_failed", "UPI se pay kiya, amount deducted, access nahi mila", "hinglish"),
        ("refund_request", "Hi, refund chahiye please, galti se buy ho gaya ?", "hinglish"),
        ("certificate_not_received", "Urgent!! Test pass kiya, certificate kab milega? thanks", "hinglish"),
        ("login_issue", "hello sir, otp nahi aa raha login ke liye asap", "hinglish"),
        ("course_access", "sir course khul nahi raha app me pls", "hinglish"),
        ("price_question", "Pls reply price kya hai spoken english ka", "hinglish"),
        ("job_guarantee_question", "Bhai internship dilwaoge kya course ke baad", "hinglish"),
        ("stop_messages", "Please help. mat bhejo message baar baar", "hinglish"),
    ],
)
def test_all_eight_intents_hinglish_responses(
    intent: str, customer_message: str, expected_lang: str
) -> None:
    generator = SupportReplyGenerator()
    record = generator.generate_reply(
        message_id="T_HI",
        intent=intent,
        customer_message=customer_message,
    )
    assert record.language == expected_lang
    assert 0 < count_words(record.draft_reply) <= 59
    assert validate_reply(
        message_id=record.message_id,
        intent=record.intent,
        draft_reply=record.draft_reply,
        customer_message=customer_message,
    ).is_valid


def test_detect_language_handles_english_me_pronoun() -> None:
    assert detect_language("Please help. unsubscribe me pls") == "english"
    assert detect_language("after certificate will companies call me ?") == "english"
    assert detect_language("sir course khul nahi raha app me") == "hinglish"


def test_duplicate_message_ids_and_missing_input_data_rejected(tmp_path: Path) -> None:
    dup_cls = tmp_path / "dup_classifications.csv"
    dup_cls.write_text(
        "message_id,intent\nM017,payment_failed\nM017,payment_failed\n",
        encoding="utf-8",
    )
    with pytest.raises(ReplyInputError, match="Duplicate message_id"):
        read_classifications_csv(dup_cls)

    with pytest.raises(FileNotFoundError):
        read_classifications_csv(tmp_path / "missing.csv")

    generator = SupportReplyGenerator()
    messages = {
        "M017": SupportMessage("M017", "2026-11-25 20:28", "Transaction failed twice, amount gone.")
    }
    classifications = {"M017": "payment_failed"}

    with pytest.raises(ReplyInputError, match="Duplicate selected message_id"):
        generator.generate_for_selection(
            messages_by_id=messages,
            classifications_by_id=classifications,
            selected_ids=("M017", "M017"),
            require_all_intents=False,
        )

    with pytest.raises(ReplyInputError, match="missing from input messages CSV"):
        generator.generate_for_selection(
            messages_by_id=messages,
            classifications_by_id={**classifications, "M999": "stop_messages"},
            selected_ids=("M017", "M999"),
            require_all_intents=False,
        )

    with pytest.raises(ReplyInputError, match="missing from Phase 3 classifications CSV"):
        generator.generate_for_selection(
            messages_by_id={
                **messages,
                "M999": SupportMessage("M999", "2026-11-25 20:28", "STOP"),
            },
            classifications_by_id=classifications,
            selected_ids=("M017", "M999"),
            require_all_intents=False,
        )


def test_optional_adapter_policy_violation_is_rejected() -> None:
    def bad_adapter(msg: str, intent: str, lang: str, draft: str) -> str:
        return "We guarantee you a 100% job placement immediately!"

    generator = SupportReplyGenerator(language_adapter=bad_adapter)
    with pytest.raises(PolicyValidationError, match="never promise"):
        generator.generate_reply(
            message_id="M046",
            intent="job_guarantee_question",
            customer_message="Hi, 100% job guarantee hai na?",
        )


def test_full_ten_selected_messages_pipeline(tmp_path: Path) -> None:
    output_csv = tmp_path / "draft_replies_10.csv"
    records, validation_results = run_reply_generation_pipeline(
        output_csv_path=output_csv,
    )

    assert len(records) == 10
    assert len(validation_results) == 10
    assert all(res.is_valid for res in validation_results)
    assert [rec.message_id for rec in records] == list(SELECTED_MESSAGE_IDS)
    assert {rec.intent for rec in records} == ALLOWED_INTENTS_SET

    # Verify Phase 3 classification intents for the 10 selected IDs.
    actual_intents = {rec.message_id: rec.intent for rec in records}
    assert actual_intents == {
        "M017": "payment_failed",
        "M023": "refund_request",
        "M005": "certificate_not_received",
        "M006": "login_issue",
        "M089": "course_access",
        "M003": "price_question",
        "M046": "job_guarantee_question",
        "M004": "stop_messages",
        "M033": "job_guarantee_question",
        "M001": "price_question",
    }

    with output_csv.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))

    assert len(rows) == 10
    assert [row["message_id"] for row in rows] == list(SELECTED_MESSAGE_IDS)
    assert all(set(row.keys()) == {"message_id", "intent", "draft_reply"} for row in rows)
    assert all(row["draft_reply"].strip() for row in rows)


def test_stop_adapter_violation_not_masked_and_refund_includes_no_refund() -> None:
    """Adapter violations on STOP are never silently ignored, and refund states 'no refund'."""
    def bad_stop_adapter(msg: str, intent: str, lang: str, draft: str) -> str:
        return f"{draft} Check our Rs 249 course too!"

    bad_gen = SupportReplyGenerator(language_adapter=bad_stop_adapter)
    with pytest.raises(PolicyValidationError, match="single line|one short|nothing else"):
        bad_gen.generate_reply(
            message_id="M004",
            intent="stop_messages",
            customer_message="STOP",
        )

    clean_gen = SupportReplyGenerator()
    rec_en = clean_gen.generate_reply(
        message_id="T_REF_EN",
        intent="refund_request",
        customer_message="bought by mistake yesterday, need refund",
    )
    assert "no refund" in rec_en.draft_reply.lower()

    rec_hi = clean_gen.generate_reply(
        message_id="M023",
        intent="refund_request",
        customer_message="Hi, refund chahiye please, galti se buy ho gaya ?",
    )
    assert "refund nahi milta" in rec_hi.draft_reply.lower()
