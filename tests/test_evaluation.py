"""Regression tests for difficult classification cases and reproducible evaluation."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import pytest

from src.classification.ai_classifier import GeminiClassifier
from src.classification.classifier import HybridClassifier
from src.config.settings import ALLOWED_INTENTS, ALLOWED_INTENTS_SET
from src.evaluation.metrics import (
    INTERNAL_EVAL_DATASET,
    evaluate_classifications,
    load_evaluation_dataset_csv,
    main as eval_main,
    run_evaluation_pipeline,
)


def test_internal_eval_dataset_covers_all_intents_and_difficulties() -> None:
    assert len(INTERNAL_EVAL_DATASET) == 40
    intents = {ex.true_intent for ex in INTERNAL_EVAL_DATASET}
    assert intents == ALLOWED_INTENTS_SET

    difficulties = {ex.difficulty for ex in INTERNAL_EVAL_DATASET}
    assert {"standard", "spelling_variation", "short", "overlapping_intent", "ambiguous"} <= difficulties

    styles = {ex.language_style for ex in INTERNAL_EVAL_DATASET}
    assert {"english", "hinglish"} <= styles


def test_evaluation_pipeline_keeps_ground_truth_separate_and_writes_all_artifacts(
    tmp_path: Path,
) -> None:
    artifacts = run_evaluation_pipeline(output_dir=tmp_path)

    assert artifacts.dataset_csv_path.is_file()
    assert artifacts.metrics_json_path.is_file()
    assert artifacts.confusion_matrix_csv_path.is_file()
    assert artifacts.report_md_path.is_file()

    # Ground-truth CSV must not mix in predictions
    with artifacts.dataset_csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == [
            "eval_id",
            "message",
            "true_intent",
            "language_style",
            "difficulty",
            "notes",
        ]
        assert "predicted_intent" not in (reader.fieldnames or [])
    loaded = load_evaluation_dataset_csv(artifacts.dataset_csv_path)
    assert len(loaded) == 40

    # Metrics JSON checks and honest disclosure checks
    metrics = json.loads(artifacts.metrics_json_path.read_text(encoding="utf-8"))
    assert metrics["disclosure"]["is_official_beep_labels"] is False
    assert metrics["disclosure"]["production_200_corpus_has_ground_truth"] is False
    assert metrics["sample_size"] == 40
    assert 0.0 <= metrics["accuracy"] <= 1.0
    assert 0.0 <= metrics["macro_f1"] <= 1.0
    assert 0.0 <= metrics["weighted_f1"] <= 1.0
    assert metrics["human_review_recommended_count"] == artifacts.human_review_count
    assert artifacts.human_review_count > 0

    # Confusion matrix CSV checks
    with artifacts.confusion_matrix_csv_path.open("r", encoding="utf-8", newline="") as handle:
        cm_rows = list(csv.DictReader(handle))
    assert [row["true_intent"] for row in cm_rows] == list(ALLOWED_INTENTS)
    for row in cm_rows:
        row_total = sum(int(row[col]) for col in ALLOWED_INTENTS)
        assert row_total == 5

    # Markdown report disclosure checks
    report_text = artifacts.report_md_path.read_text(encoding="utf-8")
    assert "NOT Beep's official labels" in report_text
    assert "no accuracy percentage is claimed on the 200-message dataset" in report_text
    assert "human support agent" in report_text.lower()


def test_difficult_overlapping_and_short_regression_cases() -> None:
    classifier = HybridClassifier(ai_classifier=None, raise_on_ai_error=False)

    overlapping_cases = [
        ("UPI se pay kiya, amount deducted, access nahi mila", "payment_failed"),
        ("module 3 locked even after payment", "course_access"),
        ("after certificate will companies call me", "job_guarantee_question"),
        ("bought yesterday, not what I expected, want my money back", "refund_request"),
    ]
    for text, expected in overlapping_cases:
        res = classifier.classify_message(text, message_id="REG_OVERLAP")
        assert res.intent == expected
        assert res.source == "rules"
        assert res.needs_human_review is False

    short_cases = ["STOP", "payment pending", "refund?", "price?", "otp?", "locked"]
    for text in short_cases:
        res = classifier.classify_message(text, message_id="REG_SHORT")
        assert res.intent in ALLOWED_INTENTS_SET


def test_ambiguous_cases_recommend_human_review_when_ai_unavailable_or_use_gemini() -> None:
    offline = HybridClassifier(ai_classifier=None, raise_on_ai_error=False)
    ambiguous_res = offline.classify_message(
        "I paid yesterday and still waiting for help", message_id="AMB_1"
    )
    assert ambiguous_res.intent in ALLOWED_INTENTS_SET
    assert ambiguous_res.source == "fallback"
    assert ambiguous_res.status == "gemini_unavailable"
    assert ambiguous_res.needs_human_review is True

    def mocked_transport(
        url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float
    ) -> dict[str, Any]:
        return {
            "candidates": [{"content": {"parts": [{"text": '{"intent": "payment_failed"}'}]}}]
        }

    ai = GeminiClassifier(api_key="test-key", transport=mocked_transport)
    online = HybridClassifier(ai_classifier=ai)
    ai_res = online.classify_message(
        "I paid yesterday and still waiting for help", message_id="AMB_1"
    )
    assert ai_res.intent == "payment_failed"
    assert ai_res.source == "gemini"
    assert ai_res.needs_human_review is False


def test_evaluation_cli_and_weighted_metrics(tmp_path: Path) -> None:
    assert eval_main(["--output-dir", str(tmp_path)]) == 0
    assert (tmp_path / "evaluation_report.md").is_file()

    report = evaluate_classifications(
        ["payment_failed", "payment_failed", "stop_messages"],
        ["payment_failed", "course_access", "stop_messages"],
    )
    assert report.accuracy == pytest.approx(2 / 3)
    assert 0.0 < report.macro_f1 < 1.0
    assert 0.0 < report.weighted_f1 < 1.0


from src.config.settings import DEFAULT_INPUT_CSV
from src.evaluation.metrics import (
    CLASSIFIER_VERSION,
    DEV_EVAL_DATASET,
    DIAGNOSTIC_EVAL_DATASET,
    FRESH_HOLDOUT_EVAL_DATASET,
    HOLDOUT_EVAL_DATASET,
    run_bilingual_evaluation_suite,
)


def test_dev_diagnostic_and_fresh_holdout_disjoint_and_complete() -> None:
    """Dev (40) is unchanged; Diagnostic (40) and Fresh Holdout (56) are balanced and disjoint."""
    assert DEV_EVAL_DATASET == INTERNAL_EVAL_DATASET
    assert len(DEV_EVAL_DATASET) == 40
    assert [ex.eval_id for ex in DEV_EVAL_DATASET] == [f"IE_{i:02d}" for i in range(1, 41)]

    assert HOLDOUT_EVAL_DATASET == DIAGNOSTIC_EVAL_DATASET
    assert len(DIAGNOSTIC_EVAL_DATASET) == 40

    assert len(FRESH_HOLDOUT_EVAL_DATASET) >= 50
    assert {ex.true_intent for ex in FRESH_HOLDOUT_EVAL_DATASET} == ALLOWED_INTENTS_SET
    assert {ex.language_style for ex in FRESH_HOLDOUT_EVAL_DATASET} == {"english", "hinglish"}
    assert {
        "standard",
        "spelling_variation",
        "abbreviation",
        "negation",
        "short",
        "overlapping_intent",
        "ambiguous",
    } <= {ex.difficulty for ex in FRESH_HOLDOUT_EVAL_DATASET}
    assert all(ex.notes.strip() for ex in FRESH_HOLDOUT_EVAL_DATASET)

    dev_texts = {ex.message.strip().lower() for ex in DEV_EVAL_DATASET}
    diag_texts = {ex.message.strip().lower() for ex in DIAGNOSTIC_EVAL_DATASET}
    with DEFAULT_INPUT_CSV.open("r", encoding="utf-8", newline="") as handle:
        prod_texts = {row["message"].strip().lower() for row in csv.DictReader(handle)}

    fresh_texts = {ex.message.strip().lower() for ex in FRESH_HOLDOUT_EVAL_DATASET}
    assert len(fresh_texts) == len(FRESH_HOLDOUT_EVAL_DATASET)
    assert fresh_texts.isdisjoint(dev_texts)
    assert fresh_texts.isdisjoint(diag_texts)
    assert fresh_texts.isdisjoint(prod_texts)


def test_bilingual_evaluation_suite_outputs_separated_reports_and_error_csv(
    tmp_path: Path,
) -> None:
    """Dev, Diagnostic, and Fresh Holdout evaluation emits all reports with honest separation."""
    suite = run_bilingual_evaluation_suite(output_dir=tmp_path)

    for path in (
        suite.dev_dataset_csv_path,
        suite.holdout_dataset_csv_path,
        suite.fresh_holdout_dataset_csv_path,
        suite.dev_report_md_path,
        suite.final_dev_report_md_path,
        suite.holdout_report_md_path,
        suite.xfail_resolution_report_md_path,
        suite.fresh_holdout_report_md_path,
        suite.error_analysis_csv_path,
        suite.confusion_matrix_csv_path,
        suite.metrics_json_path,
    ):
        assert path.is_file()

    # Fresh holdout dataset CSV must keep ground truth strictly separate from predictions
    with suite.fresh_holdout_dataset_csv_path.open("r", encoding="utf-8", newline="") as handle:
        fh_reader = csv.DictReader(handle)
        assert "predicted_intent" not in (fh_reader.fieldnames or [])
        assert len(list(fh_reader)) == len(FRESH_HOLDOUT_EVAL_DATASET)

    metrics = json.loads(suite.metrics_json_path.read_text(encoding="utf-8"))
    assert metrics["disclosure"]["is_official_beep_labels"] is False
    assert metrics["disclosure"]["holdout_rules_frozen"] is True
    assert metrics["disclosure"]["dev_vs_holdout_separated"] is True
    assert metrics["disclosure"]["classifier_version"] == CLASSIFIER_VERSION

    dev_m = metrics["benchmarks"]["development"]
    diag_m = metrics["benchmarks"]["diagnostic_regression"]
    fresh_m = metrics["benchmarks"]["fresh_holdout"]
    assert dev_m["sample_size"] == 40
    assert diag_m["sample_size"] == 40
    assert diag_m["error_count"] == 0
    assert fresh_m["sample_size"] == 56
    assert "deterministic_rule_coverage_rate" in fresh_m
    assert "human_review_rate" in fresh_m
    assert set(fresh_m["language_breakdown"]) == {"english", "hinglish"}
    assert len(fresh_m["difficulty_breakdown"]) >= 6

    dev_md = suite.final_dev_report_md_path.read_text(encoding="utf-8")
    xfail_md = suite.xfail_resolution_report_md_path.read_text(encoding="utf-8")
    fresh_md = suite.fresh_holdout_report_md_path.read_text(encoding="utf-8")
    assert "Do NOT treat development accuracy as independent holdout accuracy" in dev_md
    assert "Diagnostic / Regression Benchmark" in xfail_md
    assert "RESOLVED" in xfail_md
    assert "Independent frozen-classifier evaluation only" in fresh_md
    assert "NOT Beep's official labels" in fresh_md

    with suite.error_analysis_csv_path.open("r", encoding="utf-8", newline="") as handle:
        err_rows = list(csv.DictReader(handle))

    expected_error_count = (
        len(suite.dev_result.errors)
        + len(suite.holdout_result.errors)
        + len(suite.fresh_holdout_result.errors)
    )
    assert len(err_rows) == expected_error_count
    assert expected_error_count > 0
    for row in err_rows:
        assert row["message_id"]
        assert row["true_label"] in ALLOWED_INTENTS_SET
        assert row["predicted_label"] in ALLOWED_INTENTS_SET
        assert row["true_label"] != row["predicted_label"]
        assert row["matched_rules"]
        assert row["why_rule_failed"].strip()
        assert row["proposed_correction"].strip()


RESOLVED_DIAGNOSTIC_IDS = (
    "HO_03",
    "HO_05",
    "HO_07",
    "HO_08",
    "HO_10",
    "HO_14",
    "HO_20",
    "HO_21",
    "HO_25",
    "HO_32",
    "HO_33",
    "HO_35",
    "HO_36",
    "HO_37",
)
_DIAGNOSTIC_BY_ID = {ex.eval_id: ex for ex in DIAGNOSTIC_EVAL_DATASET}


def test_all_fourteen_diagnostic_cases_resolved_zero_remaining_errors(tmp_path: Path) -> None:
    """Confirm all 40 diagnostic regression examples now pass with zero XFAIL leftovers."""
    suite = run_bilingual_evaluation_suite(output_dir=tmp_path)
    assert len(suite.holdout_result.errors) == 0
    assert suite.holdout_result.report.correct_examples == 40
    assert suite.holdout_result.report.accuracy == 1.0


@pytest.mark.parametrize("eval_id", RESOLVED_DIAGNOSTIC_IDS)
def test_formerly_xfail_diagnostic_cases_pass_with_rules_and_evidence(eval_id: str) -> None:
    """Permanent regression test verifying all 14 formerly-XFAIL cases pass genuinely."""
    ex = _DIAGNOSTIC_BY_ID[eval_id]
    decision = HybridClassifier().classify_decision(ex.message, message_id=ex.eval_id)
    assert decision.intent == ex.true_intent
    assert decision.source == "rules"
    assert decision.needs_human_review is False
    assert decision.confidence >= 0.90
    assert decision.matched_rules
    assert decision.evidence


def test_diagnostic_repairs_do_not_introduce_false_positives() -> None:
    """Nearby negative examples must avoid false triggers from the repaired patterns."""
    clf = HybridClassifier()

    cleared_thanks = clf.classify_decision("I cleared payment last week, thanks", message_id="NEG_1")
    assert cleared_thanks.source == "fallback"
    assert cleared_thanks.needs_human_review is True
    assert cleared_thanks.intent != "course_access"

    live_broadcast = clf.classify_decision(
        "when is the live broadcast starting today?", message_id="NEG_2"
    )
    assert live_broadcast.source == "fallback"
    assert live_broadcast.needs_human_review is True
    assert live_broadcast.intent != "stop_messages"

    cert_pdf = clf.classify_decision(
        "certificate pdf download link not working", message_id="NEG_3"
    )
    assert cert_pdf.intent == "certificate_not_received"
    assert cert_pdf.source == "rules"

    cert_wrong_batch = clf.classify_decision(
        "wrong batch name printed on certificate, correction chahiye", message_id="NEG_4"
    )
    assert cert_wrong_batch.intent == "certificate_not_received"
    assert cert_wrong_batch.source == "rules"

    id_card_cert = clf.classify_decision(
        "student id card photo unclear on certificate", message_id="NEG_5"
    )
    assert id_card_cert.source == "fallback"
    assert id_card_cert.needs_human_review is True
    assert id_card_cert.intent != "login_issue"

    fee_package = clf.classify_decision(
        "what is the course fee package for Data Analytics Pro?", message_id="NEG_6"
    )
    assert fee_package.source == "fallback"
    assert fee_package.needs_human_review is True
    assert fee_package.intent != "job_guarantee_question"

    chemistry_mt = clf.classify_decision(
        "mt is the unit abbreviation in chemistry, price kya hai?", message_id="NEG_7"
    )
    assert chemistry_mt.intent == "price_question"
    assert chemistry_mt.source == "rules"
