"""Pytest suite for Phase 4 policy loading and automated reply validation."""

from __future__ import annotations

import pytest

from src.replies.policy_validator import (
    PolicyLoadError,
    PolicyValidationError,
    count_words,
    load_reply_policy,
    validate_reply,
    validate_reply_batch,
)


def test_load_reply_policy_reads_actual_company_policy() -> None:
    policy = load_reply_policy()
    assert policy.reversal_days == "5-7 working days"
    assert policy.refund_days == "7 days"
    assert policy.refund_watch_limit == "30%"
    assert policy.certificate_hours == "24 hours"
    assert policy.name_correction_hours == "48 hours"
    assert "249" in policy.regular_price
    assert "1,499" in policy.data_analytics_price
    assert policy.max_words_exclusive == 60


def test_missing_policy_file_raises(tmp_path) -> None:
    with pytest.raises(PolicyLoadError, match="not found"):
        load_reply_policy(tmp_path / "missing_policy.txt")


def test_word_count_and_empty_and_emoji_checks() -> None:
    empty_res = validate_reply(
        message_id="M_EMPTY",
        intent="login_issue",
        draft_reply="   ",
    )
    assert not empty_res.is_valid
    assert any("empty" in reason.lower() for reason in empty_res.reasons)

    sixty_words = " ".join(["word"] * 60)
    assert count_words(sixty_words) == 60
    long_res = validate_reply(
        message_id="M_LONG",
        intent="login_issue",
        draft_reply=sixty_words,
    )
    assert not long_res.is_valid
    assert any("59" in reason for reason in long_res.reasons)

    fifty_nine_words = " ".join(["word"] * 59)
    ok_res = validate_reply(
        message_id="M_59",
        intent="login_issue",
        draft_reply=fifty_nine_words,
    )
    assert ok_res.is_valid

    emoji_res = validate_reply(
        message_id="M_EMOJI",
        intent="login_issue",
        draft_reply="Please try logging in again 😊",
    )
    assert not emoji_res.is_valid
    assert any("emoji" in reason.lower() for reason in emoji_res.reasons)


def test_payment_reversal_rules_validation() -> None:
    valid = validate_reply(
        message_id="M017",
        intent="payment_failed",
        draft_reply=(
            "Sorry for the payment trouble. If debited, it will auto-reverse within "
            "5-7 working days. Please share your UPI transaction ID so we can verify."
        ),
    )
    assert valid.is_valid

    missing_days = validate_reply(
        message_id="M017",
        intent="payment_failed",
        draft_reply="Please share your UPI transaction ID so we can check.",
    )
    assert not missing_days.is_valid
    assert any("5-7 working days" in r for r in missing_days.reasons)

    missing_upi = validate_reply(
        message_id="M017",
        intent="payment_failed",
        draft_reply="Amount will auto-reverse within 5-7 working days.",
    )
    assert not missing_upi.is_valid
    assert any("UPI transaction ID" in r for r in missing_upi.reasons)

    instant_refund = validate_reply(
        message_id="M017",
        intent="payment_failed",
        draft_reply=(
            "We will give you an instant refund instead of 5-7 working days. "
            "Please share your UPI transaction ID."
        ),
    )
    assert not instant_refund.is_valid
    assert any("instant refund" in r.lower() for r in instant_refund.reasons)


def test_refund_eligibility_uncertainty_validation() -> None:
    safe_reply_en = (
        "We offer a full refund within 7 days of purchase if under 30% of the course is "
        "watched; otherwise no refund applies and we offer a course switch. Share your "
        "purchase date and watched percentage to check eligibility."
    )
    res_en = validate_reply(
        message_id="M023",
        intent="refund_request",
        draft_reply=safe_reply_en,
        customer_message="bought by mistake yesterday, need refund",
    )
    assert res_en.is_valid

    safe_reply_hi = (
        "Purchase ke 7 days ke andar agar 30% se kam course dekha ho toh full refund milta hai, "
        "warna refund nahi milta aur hum course switch offer karte hain. Eligibility check karne "
        "ke liye apni purchase date aur watched percentage share karein."
    )
    res_hi = validate_reply(
        message_id="M023",
        intent="refund_request",
        draft_reply=safe_reply_hi,
        customer_message="Hi, refund chahiye please, galti se buy ho gaya ?",
    )
    assert res_hi.is_valid

    assumed_eligible = validate_reply(
        message_id="M023",
        intent="refund_request",
        draft_reply=(
            "You are eligible for a full refund since it is within 7 days and under 30% watched, "
            "otherwise no refund applies and we offer a course switch."
        ),
        customer_message="bought by mistake, need refund",
    )
    assert not assumed_eligible.is_valid
    assert any("eligibility" in r.lower() for r in assumed_eligible.reasons)

    missing_no_refund = validate_reply(
        message_id="M023",
        intent="refund_request",
        draft_reply=(
            "Full refund within 7 days if under 30% is watched, otherwise we offer a course switch."
        ),
    )
    assert not missing_no_refund.is_valid
    assert any("no refund" in r.lower() for r in missing_no_refund.reasons)

    missing_course_switch = validate_reply(
        message_id="M023",
        intent="refund_request",
        draft_reply="Full refund applies within 7 days if under 30% is watched; otherwise no refund.",
    )
    assert not missing_course_switch.is_valid
    assert any("course switch" in r.lower() for r in missing_course_switch.reasons)


def test_certificate_timeline_validation() -> None:
    valid = validate_reply(
        message_id="M005",
        intent="certificate_not_received",
        draft_reply=(
            "Certificates are issued within 24 hours of passing the final test, and name "
            "corrections take 48 hours."
        ),
    )
    assert valid.is_valid

    missing_48h = validate_reply(
        message_id="M005",
        intent="certificate_not_received",
        draft_reply="Certificates are issued within 24 hours of passing the test.",
    )
    assert not missing_48h.is_valid
    assert any("48 hours" in r for r in missing_48h.reasons)


def test_job_guarantee_prohibition_validation() -> None:
    valid = validate_reply(
        message_id="M046",
        intent="job_guarantee_question",
        draft_reply=(
            "We do not guarantee jobs, placements, or internships. Our courses provide "
            "practical skills, practice, and a certificate."
        ),
    )
    assert valid.is_valid

    guaranteed = validate_reply(
        message_id="M046",
        intent="job_guarantee_question",
        draft_reply=(
            "We guarantee a job placement after you learn skills, practice, and earn a certificate."
        ),
    )
    assert not guaranteed.is_valid
    assert any("never promise" in r.lower() for r in guaranteed.reasons)

    missing_value_prop = validate_reply(
        message_id="M033",
        intent="job_guarantee_question",
        draft_reply="We do not guarantee jobs, placements, or internships.",
    )
    assert not missing_value_prop.is_valid
    assert any("skill" in r.lower() for r in missing_value_prop.reasons)


def test_price_accuracy_validation() -> None:
    valid = validate_reply(
        message_id="M001",
        intent="price_question",
        draft_reply=(
            "Regular courses are Rs 249 and Data Analytics Pro is Rs 1,499. "
            "There are no discount codes right now and EMI is not available."
        ),
    )
    assert valid.is_valid

    wrong_price = validate_reply(
        message_id="M001",
        intent="price_question",
        draft_reply=(
            "Regular courses are Rs 499 and Data Analytics Pro is Rs 1,499. "
            "No discount codes and EMI is not available."
        ),
    )
    assert not wrong_price.is_valid
    assert any("249" in r for r in wrong_price.reasons)


def test_stop_one_line_validation() -> None:
    valid = validate_reply(
        message_id="M004",
        intent="stop_messages",
        draft_reply="You have been unsubscribed and will no longer receive messages from us.",
    )
    assert valid.is_valid

    multiline = validate_reply(
        message_id="M004",
        intent="stop_messages",
        draft_reply="You have been unsubscribed.\nLet us know if you need help.",
    )
    assert not multiline.is_valid

    extra_content = validate_reply(
        message_id="M004",
        intent="stop_messages",
        draft_reply="You have been unsubscribed. Check our Rs 249 course anytime?",
    )
    assert not extra_content.is_valid


def test_batch_validation_rejects_duplicate_ids_and_wrong_count() -> None:
    with pytest.raises(PolicyValidationError, match="Duplicate message_id"):
        validate_reply_batch(
            [
                (
                    "M004",
                    "stop_messages",
                    "You have been unsubscribed.",
                    "STOP",
                ),
                (
                    "M004",
                    "stop_messages",
                    "You have been unsubscribed.",
                    "STOP",
                ),
            ],
            expected_count=2,
        )

    with pytest.raises(PolicyValidationError, match="Expected exactly 10"):
        validate_reply_batch(
            [("M004", "stop_messages", "You have been unsubscribed.", "STOP")],
            expected_count=10,
        )



def test_language_mismatch_and_politeness_enforced() -> None:
    """General policy checks reject language mismatches and impolite phrasing."""
    mismatch_hi_cust = validate_reply(
        message_id="M023",
        intent="login_issue",
        draft_reply=(
            "Sorry you are facing login trouble. Please try OTP reset with your registered email."
        ),
        customer_message="OTP nahi aa raha login ke liye",
    )
    assert not mismatch_hi_cust.is_valid
    assert any("language mismatch" in r.lower() for r in mismatch_hi_cust.reasons)

    mismatch_en_cust = validate_reply(
        message_id="M089",
        intent="login_issue",
        draft_reply="Login issue ke liye maafi chahte hain. Kripya apna contact share karein.",
        customer_message="forgot password, no reset email",
    )
    assert not mismatch_en_cust.is_valid
    assert any("language mismatch" in r.lower() for r in mismatch_en_cust.reasons)

    rude = validate_reply(
        message_id="M006",
        intent="login_issue",
        draft_reply="Shut up and stop asking stupid questions, try password reset.",
    )
    assert not rude.is_valid
    assert any("polite" in r.lower() for r in rude.reasons)


def test_strict_stop_price_certificate_payment_and_job_edge_cases() -> None:
    """Every intent policy rule catches subtle bypasses and omissions."""
    # STOP: reject multi-sentence, >20 words, and extra pricing/marketing text
    stop_two_sentences = validate_reply(
        message_id="M004",
        intent="stop_messages",
        draft_reply="You have been unsubscribed. Feel free to rejoin anytime.",
    )
    assert not stop_two_sentences.is_valid

    stop_too_long = validate_reply(
        message_id="M004",
        intent="stop_messages",
        draft_reply=(
            "You have been unsubscribed cleanly from all future automated alerts, notifications, "
            "updates, broadcasts, reminders, newsletters, promos, announcements, and messages starting immediately today."
        ),
    )
    assert not stop_too_long.is_valid

    # PAYMENT: reject instant refund synonyms and non-requesting UPI mention
    pay_within_24h = validate_reply(
        message_id="M017",
        intent="payment_failed",
        draft_reply=(
            "We will refund within 24 hours instead of waiting 5-7 working days. "
            "Please share your UPI transaction ID."
        ),
    )
    assert not pay_within_24h.is_valid

    pay_negated_upi = validate_reply(
        message_id="M017",
        intent="payment_failed",
        draft_reply="Amount reverses within 5-7 working days. Do not share your UPI transaction ID.",
    )
    assert not pay_negated_upi.is_valid

    # CERTIFICATE: require final test 24h AND name correction 48h context
    cert_missing_final_test = validate_reply(
        message_id="M005",
        intent="certificate_not_received",
        draft_reply="Issued within 24 hours; name correction takes 48 hours.",
    )
    assert not cert_missing_final_test.is_valid

    # PRICE: reject 2490 substring spoof, coupon promotion, and missing EMI statement
    price_spoof = validate_reply(
        message_id="M001",
        intent="price_question",
        draft_reply=(
            "Courses cost Rs 2490 and Data Analytics Pro is Rs 1,499. "
            "No discount codes and EMI is not available."
        ),
    )
    assert not price_spoof.is_valid
    assert any("249" in r for r in price_spoof.reasons)

    price_coupon_claim = validate_reply(
        message_id="M003",
        intent="price_question",
        draft_reply=(
            "Regular courses are Rs 249 and Data Analytics Pro is Rs 1,499. "
            "Use coupon code SAVE10; EMI is not available."
        ),
    )
    assert not price_coupon_claim.is_valid

    # JOB GUARANTEE: reject disguised placement promises
    job_assured = validate_reply(
        message_id="M046",
        intent="job_guarantee_question",
        draft_reply="Placement assured while building skills, practice, and a certificate.",
    )
    assert not job_assured.is_valid
