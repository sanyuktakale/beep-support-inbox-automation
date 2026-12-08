"""Policy-controlled support reply generator for Phase 4."""

from __future__ import annotations

import argparse
import csv
import logging
import sys
from collections import Counter
from collections.abc import Sequence, Callable
from dataclasses import dataclass
from pathlib import Path

from src.config.settings import (
    ALLOWED_INTENTS_SET,
    DEFAULT_INPUT_CSV,
    DEFAULT_OUTPUT_CSV,
    PROJECT_ROOT,
    configure_logging,
)
from src.processing.csv_reader import SupportMessage, read_support_messages
from src.replies.policy_validator import (
    DEFAULT_POLICY_PATH,
    Language,
    PolicyValidationError,
    ReplyPolicy,
    ValidationResult,
    detect_language,
    load_reply_policy,
    validate_reply,
    validate_reply_batch,
)

logger = logging.getLogger(__name__)

SELECTED_MESSAGE_IDS: tuple[str, ...] = (
    "M017",
    "M023",
    "M005",
    "M006",
    "M089",
    "M003",
    "M046",
    "M004",
    "M033",
    "M001",
)

DEFAULT_REPLIES_OUTPUT_CSV: Path = PROJECT_ROOT / "data" / "output" / "draft_replies_10.csv"
DEFAULT_REPLY_PROMPT_PATH: Path = PROJECT_ROOT / "prompts" / "reply_prompt.txt"
REPLY_OUTPUT_COLUMNS: tuple[str, str, str] = ("message_id", "intent", "draft_reply")

LanguageAdapter = Callable[[str, str, Language, str], str]


class ReplyInputError(ValueError):
    """Raised when Phase 3 classification data or selected message IDs are invalid."""


@dataclass(frozen=True)
class DraftReplyRecord:
    """Generated and policy-validated draft reply for a support message."""

    message_id: str
    intent: str
    draft_reply: str
    language: Language
    customer_message: str


def read_classifications_csv(classifications_path: Path | str) -> dict[str, str]:
    """Read Phase 3 classifications CSV (message_id, intent) into an ordered mapping."""
    path = Path(classifications_path)
    if not path.is_file():
        raise FileNotFoundError(f"Phase 3 classifications file not found: {path}")

    classifications: dict[str, str] = {}
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ReplyInputError(f"Classifications CSV is empty or missing header: {path}")

        missing_cols = [col for col in ("message_id", "intent") if col not in reader.fieldnames]
        if missing_cols:
            raise ReplyInputError(
                f"Classifications CSV missing required columns {missing_cols}: {path}"
            )

        for row_num, row in enumerate(reader, start=2):
            if None in row:
                raise ReplyInputError(
                    f"Classifications CSV row {row_num} has unexpected extra columns"
                )
            msg_id = row.get("message_id")
            intent = row.get("intent")
            if msg_id is None or not msg_id.strip():
                raise ReplyInputError(f"Classifications CSV row {row_num} has empty message_id")
            if intent is None or not intent.strip():
                raise ReplyInputError(
                    f"Classifications CSV row {row_num} (message_id={msg_id!r}) has empty intent"
                )
            cleaned_id = msg_id.strip()
            cleaned_intent = intent.strip()
            if cleaned_id in classifications:
                raise ReplyInputError(
                    f"Duplicate message_id {msg_id!r} found in classifications CSV"
                )
            if cleaned_intent not in ALLOWED_INTENTS_SET:
                raise ReplyInputError(
                    f"Invalid intent {intent!r} for message_id={msg_id!r} in {path}"
                )
            classifications[cleaned_id] = cleaned_intent

    if not classifications:
        raise ReplyInputError(f"Classifications CSV contains zero records: {path}")
    return classifications


def _build_template_reply(intent: str, language: Language, policy: ReplyPolicy) -> str:
    """Build a deterministic, policy-compliant draft reply from parsed ReplyPolicy values."""
    if intent == "payment_failed":
        if language == "hinglish":
            return (
                f"Payment issue ke liye maafi chahte hain. Agar amount debit hua hai, "
                f"toh yeh {policy.reversal_days} mein auto-reverse ho jayega. "
                f"Kripya apna UPI transaction ID share karein taaki hum check kar sakein."
            )
        return (
            f"Sorry for the payment trouble. If the amount was debited, it will auto-reverse "
            f"within {policy.reversal_days}. Please share your UPI transaction ID so we can "
            f"verify this for you."
        )

    if intent == "refund_request":
        if language == "hinglish":
            return (
                f"Purchase ke {policy.refund_days} ke andar agar {policy.refund_watch_limit} se "
                f"kam course dekha ho toh full refund milta hai, warna refund nahi milta aur "
                f"hum course switch offer karte hain. Eligibility check karne ke liye apni "
                f"purchase date aur watched percentage share karein."
            )
        return (
            f"We offer a full refund within {policy.refund_days} of purchase if under "
            f"{policy.refund_watch_limit} of the course is watched; otherwise no refund applies "
            f"and we offer a course switch. Please share your purchase date and watched "
            f"percentage so we can check eligibility."
        )

    if intent == "certificate_not_received":
        if language == "hinglish":
            return (
                f"Final test pass karne ke liye badhai. Certificate test pass karne ke "
                f"{policy.certificate_hours} ke andar issue hota hai, aur name correction mein "
                f"{policy.name_correction_hours} lagte hain. Status check karne ke liye apna "
                f"registered email ya phone number share karein."
            )
        return (
            f"Congratulations on passing your test. Certificates are issued within "
            f"{policy.certificate_hours} of passing the final test, and name corrections take "
            f"{policy.name_correction_hours}. Please share your registered email or phone "
            f"number so we can check your status."
        )

    if intent == "login_issue":
        if language == "hinglish":
            return (
                "Login issue ke liye maafi chahte hain. Kripya apna registered phone number ya "
                "email verify karein, network check karein, aur naya OTP ya password reset try "
                "karein. Problem bani rahe toh apna registered contact share karein."
            )
        return (
            "Sorry you are facing login trouble. Please verify your registered phone number "
            "or email, check your internet connection, and try a fresh OTP or password reset. "
            "If the issue continues, share your registered contact details."
        )

    if intent == "course_access":
        if language == "hinglish":
            return (
                "Course access issue ke liye maafi chahte hain. Kripya app refresh karke "
                "registered account se dubara login karein aur My Courses section check karein. "
                "Module abhi bhi locked ho toh apna registered number aur course name share karein."
            )
        return (
            "Sorry for the course access issue. Please refresh the app, log back in with "
            "your registered account, and check My Courses. If the module is still locked "
            "or not loading, share your registered number and course name."
        )

    if intent == "price_question":
        if language == "hinglish":
            return (
                f"Hamare regular courses {policy.regular_price} per course hain, aur Data "
                f"Analytics Pro {policy.data_analytics_price} ka hai. Abhi koi discount code "
                f"available nahi hai aur EMI option bhi available nahi hai. Batayein aap kaunsa "
                f"course join karna chahte hain."
            )
        return (
            f"Our regular courses are {policy.regular_price} each, and Data Analytics Pro is "
            f"{policy.data_analytics_price}. There are no discount codes available right now "
            f"and EMI is not available. Let us know which course you want to join."
        )

    if intent == "job_guarantee_question":
        if language == "hinglish":
            return (
                "Hum job, placement, ya internship ki guarantee nahi dete hain. Hamare courses "
                "aapko practical skills sikhate hain, practice dete hain, aur completion par "
                "ek certificate provide karte hain."
            )
        return (
            "We do not guarantee jobs, placements, or internships. Our courses help you build "
            "practical skills, get hands-on practice, and earn a completion certificate."
        )

    if intent == "stop_messages":
        if language == "hinglish":
            return "Aapko unsubscribe kar diya gaya hai aur ab messages nahi aayenge."
        return "You have been unsubscribed and will no longer receive messages from us."

    raise ReplyInputError(f"Unsupported intent for reply generation: {intent!r}")


class SupportReplyGenerator:
    """Generates and validates policy-controlled draft replies."""

    def __init__(
        self,
        *,
        policy: ReplyPolicy | None = None,
        policy_path: Path = DEFAULT_POLICY_PATH,
        language_adapter: LanguageAdapter | None = None,
    ) -> None:
        self.policy = policy or load_reply_policy(policy_path)
        self.language_adapter = language_adapter

    def generate_reply(
        self,
        *,
        message_id: str,
        intent: str,
        customer_message: str,
    ) -> DraftReplyRecord:
        """Generate and policy-validate a single draft reply."""
        if intent not in ALLOWED_INTENTS_SET:
            raise ReplyInputError(f"Intent {intent!r} is not an approved intent")
        if not customer_message or not customer_message.strip():
            raise ReplyInputError(f"Customer message for {message_id!r} is empty")

        language = detect_language(customer_message)
        draft = _build_template_reply(intent, language, self.policy)

        if self.language_adapter is not None:
            draft = self.language_adapter(customer_message, intent, language, draft)

        draft = draft.strip()
        validation = validate_reply(
            message_id=message_id,
            intent=intent,
            draft_reply=draft,
            customer_message=customer_message,
            policy=self.policy,
        )
        if not validation.is_valid:
            raise PolicyValidationError(
                [f"{message_id} ({intent}): " + "; ".join(validation.reasons)]
            )

        return DraftReplyRecord(
            message_id=message_id,
            intent=intent,
            draft_reply=draft,
            language=language,
            customer_message=customer_message,
        )

    def generate_for_selection(
        self,
        *,
        messages_by_id: dict[str, SupportMessage],
        classifications_by_id: dict[str, str],
        selected_ids: Sequence[str] = SELECTED_MESSAGE_IDS,
        require_all_intents: bool = True,
    ) -> tuple[list[DraftReplyRecord], list[ValidationResult]]:
        """Generate and validate draft replies for an exact sequence of selected message IDs."""
        if not selected_ids:
            raise ReplyInputError("Selected message IDs list must not be empty")

        seen: set[str] = set()
        for mid in selected_ids:
            cleaned = mid.strip()
            if not cleaned:
                raise ReplyInputError("Selected message IDs contain an empty ID")
            if cleaned in seen:
                raise ReplyInputError(f"Duplicate selected message_id: {mid!r}")
            seen.add(cleaned)

        missing_in_messages = [mid for mid in selected_ids if mid not in messages_by_id]
        if missing_in_messages:
            raise ReplyInputError(
                f"Selected message IDs missing from input messages CSV: {missing_in_messages}"
            )

        missing_in_classifications = [
            mid for mid in selected_ids if mid not in classifications_by_id
        ]
        if missing_in_classifications:
            raise ReplyInputError(
                "Selected message IDs missing from Phase 3 classifications CSV: "
                f"{missing_in_classifications}"
            )

        selected_intents = {classifications_by_id[mid] for mid in selected_ids}
        if require_all_intents and selected_intents != ALLOWED_INTENTS_SET:
            missing_intents = sorted(ALLOWED_INTENTS_SET - selected_intents)
            raise ReplyInputError(
                f"Selected messages do not cover all 8 approved intents; missing {missing_intents}"
            )

        records: list[DraftReplyRecord] = []
        for mid in selected_ids:
            msg = messages_by_id[mid]
            intent = classifications_by_id[mid]
            records.append(
                self.generate_reply(
                    message_id=msg.message_id,
                    intent=intent,
                    customer_message=msg.message,
                )
            )

        validation_results = validate_reply_batch(
            [
                (rec.message_id, rec.intent, rec.draft_reply, rec.customer_message)
                for rec in records
            ],
            expected_count=len(selected_ids),
            policy=self.policy,
        )
        return records, validation_results


def write_draft_replies_csv(
    records: Sequence[DraftReplyRecord],
    output_path: Path | str,
) -> Path:
    """Write intermediate Phase 4 draft replies CSV (message_id, intent, draft_reply)."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(REPLY_OUTPUT_COLUMNS)
        for rec in records:
            writer.writerow((rec.message_id, rec.intent, rec.draft_reply))

    logger.info("Wrote %d draft reply rows to %s", len(records), path)
    return path


def run_reply_generation_pipeline(
    *,
    input_csv_path: Path = DEFAULT_INPUT_CSV,
    classifications_csv_path: Path = DEFAULT_OUTPUT_CSV,
    policy_path: Path = DEFAULT_POLICY_PATH,
    output_csv_path: Path = DEFAULT_REPLIES_OUTPUT_CSV,
    selected_ids: Sequence[str] = SELECTED_MESSAGE_IDS,
    expected_input_count: int | None = 200,
    require_all_intents: bool = True,
    language_adapter: LanguageAdapter | None = None,
) -> tuple[list[DraftReplyRecord], list[ValidationResult]]:
    """Run the end-to-end Phase 4 draft reply generation and validation pipeline."""
    messages = read_support_messages(input_csv_path, expected_count=expected_input_count)
    messages_by_id = {msg.message_id: msg for msg in messages}
    classifications_by_id = read_classifications_csv(classifications_csv_path)

    generator = SupportReplyGenerator(
        policy_path=policy_path,
        language_adapter=language_adapter,
    )
    records, validation_results = generator.generate_for_selection(
        messages_by_id=messages_by_id,
        classifications_by_id=classifications_by_id,
        selected_ids=selected_ids,
        require_all_intents=require_all_intents,
    )
    write_draft_replies_csv(records, output_csv_path)

    lang_counts = Counter(rec.language for rec in records)
    intent_counts = Counter(rec.intent for rec in records)
    logger.info(
        "Phase 4 reply generation complete: count=%d languages=%s intents=%s",
        len(records),
        dict(lang_counts),
        dict(intent_counts),
    )
    return records, validation_results


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run Phase 4 policy-controlled support reply generation."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=DEFAULT_INPUT_CSV,
        help="Path to original support messages CSV.",
    )
    parser.add_argument(
        "--classifications",
        type=Path,
        default=DEFAULT_OUTPUT_CSV,
        help="Path to Phase 3 classifications CSV.",
    )
    parser.add_argument(
        "--policy",
        type=Path,
        default=DEFAULT_POLICY_PATH,
        help="Path to company reply policy file.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_REPLIES_OUTPUT_CSV,
        help="Path to output draft replies CSV.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for Phase 4 reply generation."""
    configure_logging("INFO")
    args = _build_arg_parser().parse_args(argv)
    try:
        records, _ = run_reply_generation_pipeline(
            input_csv_path=args.input,
            classifications_csv_path=args.classifications,
            policy_path=args.policy,
            output_csv_path=args.output,
        )
    except (FileNotFoundError, ValueError) as exc:
        logger.error("Reply generation failed: %s", exc)
        return 1

    print(f"Generated and validated {len(records)} draft replies successfully.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
