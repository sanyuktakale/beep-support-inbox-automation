"""End-to-end integration and regression tests for Phases 1 through 6."""

from __future__ import annotations

import csv
import hashlib
import logging
import os
from pathlib import Path
from typing import Any

import openpyxl
import pytest

from src.classification.ai_classifier import (
    GeminiAPIError,
    GeminiClassifier,
)
from src.classification.classifier import HybridClassifier
from src.config.settings import ALLOWED_INTENTS_SET, DEFAULT_INPUT_CSV, get_settings
from src.evaluation.metrics import (
    MANUAL_EVAL_DATASET,
    evaluate_classifications,
    format_evaluation_report,
)
from src.export import exporter as exporter_mod
from src.export.cost_calculator import UNAVAILABLE_LABEL, APIUsageRecord, calculate_api_cost
from src.export.exporter import ExportValidationError, run_export_pipeline
from src.main import main as cli_main
from src.main import run_full_pipeline
from src.processing.csv_reader import CSVValidationError
from src.replies import reply_generator as reply_mod
from src.replies.policy_validator import validate_reply
from src.replies.reply_generator import SELECTED_MESSAGE_IDS, ReplyInputError


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_end_to_end_full_pipeline_on_200_messages(tmp_path: Path) -> None:
    before_hash = _sha256(DEFAULT_INPUT_CSV)

    result = run_full_pipeline(output_dir=tmp_path)

    assert _sha256(DEFAULT_INPUT_CSV) == before_hash
    assert len(result.classification_results) == 200
    assert result.classification_fallback_count == 0
    assert len(result.draft_replies) == 10
    assert result.export_result.total_messages == 200
    assert result.export_result.selected_replies_count == 10
    assert result.export_result.approved_replies_count == 10
    assert result.export_result.rejected_replies_count == 0
    assert set(result.export_result.intent_counts) == ALLOWED_INTENTS_SET
    assert sum(result.export_result.intent_counts.values()) == 200

    paths = result.export_result.paths
    assert (tmp_path / "classifications.csv").is_file()
    assert (tmp_path / "draft_replies_10.csv").is_file()
    assert paths.xlsx_path.is_file()
    assert paths.csv_path.is_file()
    assert paths.submission_csv_path.is_file()
    assert paths.cost_csv_path.is_file()
    assert paths.summary_txt_path.is_file()

    with paths.submission_csv_path.open("r", encoding="utf-8", newline="") as handle:
        sub_rows = list(csv.DictReader(handle))
    assert len(sub_rows) == 200
    assert list(sub_rows[0].keys()) == ["message_id", "intent", "draft_reply"]
    assert sum(1 for row in sub_rows if row["draft_reply"].strip()) == 10
    assert sum(1 for row in sub_rows if row["draft_reply"] == "") == 190

    wb = openpyxl.load_workbook(paths.xlsx_path)
    assert wb.sheetnames == [
        "Support Inbox",
        "Intent Summary",
        "Reply Review",
        "API Cost Report",
    ]


def test_cli_full_and_individual_phase_entrypoints_work(tmp_path: Path) -> None:
    full_dir = tmp_path / "full"
    assert cli_main(["--full", "--output-dir", str(full_dir)]) == 0
    assert (full_dir / "support_results.xlsx").is_file()

    phase3_csv = tmp_path / "phase3.csv"
    assert cli_main(["--output", str(phase3_csv)]) == 0
    assert phase3_csv.is_file()

    phase4_csv = tmp_path / "phase4.csv"
    assert (
        reply_mod.main(
            [
                "--classifications",
                str(phase3_csv),
                "--output",
                str(phase4_csv),
            ]
        )
        == 0
    )
    assert phase4_csv.is_file()

    phase5_dir = tmp_path / "phase5"
    assert (
        exporter_mod.main(
            [
                "--classifications",
                str(phase3_csv),
                "--replies",
                str(phase4_csv),
                "--output-dir",
                str(phase5_dir),
            ]
        )
        == 0
    )
    assert (phase5_dir / "support_results.xlsx").is_file()


def test_manual_eval_dataset_metrics_and_confusion_matrix() -> None:
    classifier = HybridClassifier()
    y_true = [expected for _, _, expected in MANUAL_EVAL_DATASET]
    y_pred = [
        classifier.classify_message(text, message_id=mid).intent
        for mid, text, _ in MANUAL_EVAL_DATASET
    ]

    report = evaluate_classifications(y_true, y_pred)
    assert report.total_examples == 24
    assert report.correct_examples == 24
    assert report.accuracy == 1.0
    assert report.macro_f1 == 1.0
    for intent in ALLOWED_INTENTS_SET:
        assert report.per_class[intent].support == 3
        assert report.per_class[intent].f1 == 1.0
    formatted = format_evaluation_report(report)
    assert "Accuracy:      100.00%" in formatted
    assert "Confusion Matrix" in formatted


def test_regression_empty_input_and_missing_files_halt_pipeline(tmp_path: Path) -> None:
    out_missing = tmp_path / "out_missing"
    with pytest.raises(FileNotFoundError):
        run_full_pipeline(
            input_csv_path=tmp_path / "does_not_exist.csv",
            output_dir=out_missing,
        )
    assert not (out_missing / "support_results.xlsx").exists()

    empty_csv = tmp_path / "empty.csv"
    empty_csv.write_text("message_id,received_at,message\n", encoding="utf-8")
    out_empty = tmp_path / "out_empty"
    with pytest.raises(CSVValidationError, match="zero data records"):
        run_full_pipeline(
            input_csv_path=empty_csv,
            output_dir=out_empty,
            expected_count=0,
        )
    assert not (out_empty / "support_results.xlsx").exists()


def test_regression_malformed_csv_halts_pipeline(tmp_path: Path) -> None:
    malformed = tmp_path / "malformed.csv"
    malformed.write_text("message_id,message\nM1,STOP\n", encoding="utf-8")
    out_dir = tmp_path / "out_bad"
    with pytest.raises(CSVValidationError, match="missing required columns"):
        run_full_pipeline(
            input_csv_path=malformed,
            output_dir=out_dir,
            expected_count=0,
        )
    assert not (out_dir / "support_results.xlsx").exists()


def test_regression_missing_api_key_and_secret_never_logged(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    secret = "AIzaSy-DO-NOT-LOG-THIS-KEY-98765"
    monkeypatch.setenv("GEMINI_API_KEY", secret)
    settings = get_settings(env_path=None)
    assert secret not in repr(settings)

    def ok_transport(
        url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float
    ) -> dict[str, Any]:
        return {"candidates": [{"content": {"parts": [{"text": '{"intent": "course_access"}'}]}}]}

    ai = GeminiClassifier.from_settings(settings, transport=ok_transport)
    classifier = HybridClassifier(ai_classifier=ai)
    res = classifier.classify_message("Need general help with my profile", message_id="AMB_LOG")
    assert res.intent == "course_access"
    assert secret not in caplog.text

    no_key_classifier = HybridClassifier(ai_classifier=GeminiClassifier(api_key=None))
    fallback_res = no_key_classifier.classify_message(
        "Need general help with my profile", message_id="AMB_NOKEY"
    )
    assert fallback_res.source == "fallback"
    assert fallback_res.status == "gemini_unavailable"


def test_regression_gemini_api_failure_and_invalid_classification(tmp_path: Path) -> None:
    def failing_transport(
        url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float
    ) -> dict[str, Any]:
        raise GeminiAPIError("Simulated 500 error")

    ai = GeminiClassifier(api_key="test-key", transport=failing_transport)
    classifier = HybridClassifier(ai_classifier=ai, raise_on_ai_error=False)
    res = classifier.classify_message("Unclear inquiry without keywords", message_id="ERR_1")
    assert res.source == "fallback"
    assert res.status == "gemini_error"

    # Invalid classification label in Phase 3 output halts Phase 4
    bad_cls = tmp_path / "bad_cls.csv"
    bad_cls.write_text("message_id,intent\nM017,not_a_real_intent\n", encoding="utf-8")
    with pytest.raises(ReplyInputError, match="Invalid intent"):
        reply_mod.read_classifications_csv(bad_cls)


def test_regression_missing_reply_and_policy_violation(tmp_path: Path) -> None:
    # Missing selected ID stops Phase 4
    with pytest.raises(ReplyInputError, match="missing from input messages CSV"):
        reply_mod.run_reply_generation_pipeline(
            selected_ids=(*SELECTED_MESSAGE_IDS[:-1], "M999"),
            output_csv_path=tmp_path / "unused.csv",
            require_all_intents=False,
        )

    # Policy violation is explicitly rejected (never silently approved)
    bad_refund = validate_reply(
        message_id="M023",
        intent="refund_request",
        draft_reply="You are eligible for a full refund right away!",
        customer_message="Hi, refund chahiye please, galti se buy ho gaya ?",
    )
    assert not bad_refund.is_valid
    assert any("eligibility" in reason.lower() or "7 days" in reason for reason in bad_refund.reasons)


def test_regression_missing_token_usage_and_duplicate_records(tmp_path: Path) -> None:
    summary = calculate_api_cost(
        [
            APIUsageRecord("r1", "gemini-2.5-flash", success=True, input_tokens=None, output_tokens=None),
            APIUsageRecord("r1", "gemini-2.5-flash", success=True, input_tokens=None, output_tokens=None),
        ]
    )
    assert summary.usage_status == "unavailable"
    assert summary.rows[0].total_requests == 1
    assert summary.rows[0].to_export_dict()["input_tokens"] == UNAVAILABLE_LABEL

    dup_input = tmp_path / "dup_input.csv"
    with dup_input.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["message_id", "received_at", "message"])
        writer.writerow(["M001", "2026-11-10 09:55", "STOP"])
        writer.writerow(["M001", "2026-11-10 09:56", "unsubscribe me"])

    with pytest.raises(CSVValidationError, match="Duplicate message_id"):
        run_full_pipeline(
            input_csv_path=dup_input,
            output_dir=tmp_path / "out_dup",
            expected_count=0,
        )


def test_regression_export_failure_on_mismatched_phase_outputs(tmp_path: Path) -> None:
    input_csv = tmp_path / "in.csv"
    input_csv.write_text(
        "message_id,received_at,message\nM017,2026-11-25 20:28,Transaction failed\n",
        encoding="utf-8",
    )
    cls_csv = tmp_path / "cls.csv"
    cls_csv.write_text("message_id,intent\nM017,payment_failed\n", encoding="utf-8")
    replies_csv = tmp_path / "rep.csv"
    replies_csv.write_text(
        "message_id,intent,draft_reply\nM017,refund_request,Mismatch intent\n",
        encoding="utf-8",
    )
    out_dir = tmp_path / "out_fail"
    with pytest.raises(ExportValidationError, match="intent mismatch"):
        run_export_pipeline(
            input_csv_path=input_csv,
            classifications_csv_path=cls_csv,
            draft_replies_csv_path=replies_csv,
            output_dir=out_dir,
            expected_input_count=1,
        )
    assert not (out_dir / "support_results.xlsx").exists()


@pytest.mark.skipif(
    os.environ.get("RUN_LIVE_GEMINI_SMOKE") != "1" or not os.environ.get("GEMINI_API_KEY"),
    reason="Optional live Gemini smoke test requires RUN_LIVE_GEMINI_SMOKE=1 and GEMINI_API_KEY",
)
def test_optional_live_gemini_smoke() -> None:
    settings = get_settings(env_path=None)
    ai = GeminiClassifier.from_settings(settings)
    intent = ai.classify("Hello, I need help checking why my course is not visible.")
    assert intent in ALLOWED_INTENTS_SET
