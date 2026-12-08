"""CLI entrypoint for Phase 3 hybrid support message classification."""

from __future__ import annotations

import argparse
import csv
import logging
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from src.classification.ai_classifier import AIClassificationError, GeminiClassifier, validate_intent
from src.classification.classifier import ClassificationResult, HybridClassifier
from src.config.settings import (
    ALLOWED_INTENTS,
    DEFAULT_INPUT_CSV,
    configure_logging,
    get_settings,
)
from src.export.cost_calculator import (
    DEFAULT_PRICING_CONFIG_PATH,
    DEFAULT_USAGE_LOG_PATH,
    APIUsageRecord,
    PricingConfigError,
    load_pricing_config,
)
from src.export.exporter import DEFAULT_EXPORT_DIR, ExportResult, run_export_pipeline
from src.processing.csv_reader import CSVValidationError, read_support_messages
from src.replies.policy_validator import DEFAULT_POLICY_PATH, PolicyLoadError, load_reply_policy
from src.replies.reply_generator import (
    SELECTED_MESSAGE_IDS,
    DraftReplyRecord,
    run_reply_generation_pipeline,
)

logger = logging.getLogger(__name__)

OUTPUT_COLUMNS: tuple[str, str] = ("message_id", "intent")
AUDIT_COLUMNS: tuple[str, ...] = (
    "message_id",
    "intent",
    "confidence",
    "source",
    "needs_human_review",
    "matched_rules",
    "evidence",
)


def write_classifications_csv(
    results: Sequence[ClassificationResult],
    output_path: Path | str,
) -> Path:
    """Write intermediate Phase 3 classifications (message_id, intent) preserving order."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(OUTPUT_COLUMNS)
        for result in results:
            validated_intent = validate_intent(result.intent)
            writer.writerow((result.message_id, validated_intent))

    logger.info("Wrote %d classification rows to %s", len(results), path)
    return path


def write_classification_audit_csv(
    results: Sequence[ClassificationResult],
    output_path: Path | str,
) -> Path:
    """Write internal 200-message classification audit CSV with confidence and evidence."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(AUDIT_COLUMNS)
        for result in results:
            validated_intent = validate_intent(result.intent)
            writer.writerow(
                (
                    result.message_id,
                    validated_intent,
                    f"{result.confidence:.2f}",
                    result.source,
                    str(result.needs_human_review).lower(),
                    "|".join(result.matched_rules),
                    "; ".join(result.evidence),
                )
            )

    logger.info("Wrote %d classification audit rows to %s", len(results), path)
    return path


def run_classification_pipeline(
    *,
    input_csv_path: Path | None = None,
    output_csv_path: Path | None = None,
    audit_csv_path: Path | None = None,
    expected_count: int | None = None,
    enable_ai_fallback: bool | None = None,
    strict_ai: bool = False,
    ai_classifier: GeminiClassifier | None = None,
) -> list[ClassificationResult]:
    """Execute the end-to-end Phase 3 classification pipeline."""
    settings = get_settings(
        input_csv_path=input_csv_path,
        output_csv_path=output_csv_path,
        enable_ai_fallback=enable_ai_fallback,
        expected_record_count=expected_count,
    )
    configure_logging(settings.log_level)

    resolved_expected_count: int | None = (
        None if settings.expected_record_count <= 0 else settings.expected_record_count
    )
    messages = read_support_messages(
        settings.input_csv_path,
        expected_count=resolved_expected_count,
    )

    resolved_ai = ai_classifier or GeminiClassifier.from_settings(settings)
    classifier = HybridClassifier(
        ai_classifier=resolved_ai,
        raise_on_ai_error=strict_ai,
    )
    results = classifier.classify_batch(messages)

    if len(results) != len(messages):
        raise RuntimeError(
            f"Classification count mismatch: expected {len(messages)}, got {len(results)}"
        )
    for src_msg, result in zip(messages, results):
        if src_msg.message_id != result.message_id:
            raise RuntimeError(
                f"Order/ID mismatch: expected {src_msg.message_id!r}, got {result.message_id!r}"
            )
        validate_intent(result.intent)

    write_classifications_csv(results, settings.output_csv_path)
    resolved_audit_path = audit_csv_path or (
        settings.output_csv_path.parent / "classification_audit_200.csv"
    )
    write_classification_audit_csv(results, resolved_audit_path)

    intent_counts = Counter(result.intent for result in results)
    source_counts = Counter(result.source for result in results)
    fallback_errors = [result for result in results if result.source == "fallback"]

    logger.info(
        "Summary: total=%d sources=%s intents=%s",
        len(results),
        dict(source_counts),
        {intent: intent_counts.get(intent, 0) for intent in ALLOWED_INTENTS},
    )
    if fallback_errors:
        logger.warning(
            "%d message(s) used explicit fallback due to AI unavailability/error",
            len(fallback_errors),
        )

    return results


@dataclass(frozen=True)
class FullPipelineResult:
    """End-to-end result across Phases 1 through 5."""

    classification_results: list[ClassificationResult]
    classification_fallback_count: int
    draft_replies: list[DraftReplyRecord]
    export_result: ExportResult


def run_full_pipeline(
    *,
    input_csv_path: Path | None = None,
    output_dir: Path = DEFAULT_EXPORT_DIR,
    policy_path: Path = DEFAULT_POLICY_PATH,
    pricing_path: Path = DEFAULT_PRICING_CONFIG_PATH,
    usage_log_path: Path = DEFAULT_USAGE_LOG_PATH,
    usage_records: Sequence[APIUsageRecord] | None = None,
    expected_count: int | None = None,
    enable_ai_fallback: bool | None = None,
    strict_ai: bool = False,
    ai_classifier: GeminiClassifier | None = None,
    selected_ids: Sequence[str] = SELECTED_MESSAGE_IDS,
    require_all_intents: bool = True,
) -> FullPipelineResult:
    """Execute Phases 1 through 5 in order, stopping immediately on any stage failure."""
    resolved_input = input_csv_path or DEFAULT_INPUT_CSV
    resolved_output_dir = Path(output_dir)
    classifications_csv = resolved_output_dir / "classifications.csv"
    replies_csv = resolved_output_dir / "draft_replies_10.csv"

    # Phase 1: Configuration, policy, and pricing validation
    settings = get_settings(
        input_csv_path=resolved_input,
        output_csv_path=classifications_csv,
        enable_ai_fallback=enable_ai_fallback,
        expected_record_count=expected_count,
    )
    configure_logging(settings.log_level)
    load_reply_policy(policy_path)
    load_pricing_config(pricing_path)

    # Phases 2 & 3: CSV preprocessing/validation + hybrid intent classification
    classification_results = run_classification_pipeline(
        input_csv_path=settings.input_csv_path,
        output_csv_path=classifications_csv,
        expected_count=settings.expected_record_count,
        enable_ai_fallback=settings.enable_ai_fallback,
        strict_ai=strict_ai,
        ai_classifier=ai_classifier,
    )
    fallback_count = sum(1 for res in classification_results if res.source == "fallback")

    resolved_expected_count: int | None = (
        None if settings.expected_record_count <= 0 else settings.expected_record_count
    )

    # Phase 4: Policy-controlled reply generation & validation
    draft_replies, _ = run_reply_generation_pipeline(
        input_csv_path=settings.input_csv_path,
        classifications_csv_path=classifications_csv,
        policy_path=policy_path,
        output_csv_path=replies_csv,
        selected_ids=selected_ids,
        expected_input_count=resolved_expected_count,
        require_all_intents=require_all_intents,
    )

    # Phase 5: Excel, CSV, API cost report, and summary export
    export_result = run_export_pipeline(
        input_csv_path=settings.input_csv_path,
        classifications_csv_path=classifications_csv,
        draft_replies_csv_path=replies_csv,
        policy_path=policy_path,
        pricing_path=pricing_path,
        usage_log_path=usage_log_path,
        usage_records=usage_records,
        output_dir=resolved_output_dir,
        expected_input_count=resolved_expected_count,
    )

    return FullPipelineResult(
        classification_results=classification_results,
        classification_fallback_count=fallback_count,
        draft_replies=draft_replies,
        export_result=export_result,
    )


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run support inbox classification (Phase 3) or the complete Phase 1-5 pipeline (--full)."
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="Run the complete Phases 1-5 end-to-end pipeline in order.",
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=None,
        help="Path to input CSV (defaults to data/input/support_messages_200.csv).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Path to Phase 3 output CSV (defaults to data/output/classifications.csv).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_EXPORT_DIR,
        help="Output directory when running --full (defaults to data/output).",
    )
    parser.add_argument(
        "--expected-count",
        type=int,
        default=None,
        help="Expected input row count (defaults to 200; set 0 to disable count check).",
    )
    parser.add_argument(
        "--no-ai",
        action="store_true",
        help="Disable Gemini AI fallback and use deterministic rules only.",
    )
    parser.add_argument(
        "--strict-ai",
        action="store_true",
        help="Fail with non-zero exit if an ambiguous message encounters Gemini unavailability or error.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint returning process exit code."""
    parser = _build_arg_parser()
    args = parser.parse_args(argv)

    try:
        if args.full:
            full_result = run_full_pipeline(
                input_csv_path=args.input,
                output_dir=args.output_dir,
                expected_count=args.expected_count,
                enable_ai_fallback=False if args.no_ai else None,
                strict_ai=args.strict_ai,
            )
            print(
                f"Full pipeline complete: {full_result.export_result.total_messages} messages "
                f"classified, {full_result.export_result.approved_replies_count}/"
                f"{full_result.export_result.selected_replies_count} replies approved, "
                f"exported to {full_result.export_result.paths.xlsx_path}"
            )
            return 0

        results = run_classification_pipeline(
            input_csv_path=args.input,
            output_csv_path=args.output,
            expected_count=args.expected_count,
            enable_ai_fallback=False if args.no_ai else None,
            strict_ai=args.strict_ai,
        )
    except (
        FileNotFoundError,
        CSVValidationError,
        AIClassificationError,
        PolicyLoadError,
        PricingConfigError,
        ValueError,
    ) as exc:
        logger.error("Pipeline failed: %s", exc)
        return 1

    print(f"Classified {len(results)} messages successfully.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
