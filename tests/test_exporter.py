"""Pytest suite for Phase 5 Excel, CSV, and summary export engine."""

from __future__ import annotations

import csv
import hashlib
from pathlib import Path

import openpyxl
import pandas as pd
import pytest

from src.config.settings import ALLOWED_INTENTS, DEFAULT_INPUT_CSV
from src.export.exporter import (
    SHEET_API_COST_REPORT,
    SHEET_INTENT_SUMMARY,
    SHEET_REPLY_REVIEW,
    SHEET_SUPPORT_INBOX,
    ExportValidationError,
    run_export_pipeline,
    validate_submission_csv,
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_full_phase5_export_outputs_and_workbook_structure(tmp_path: Path) -> None:
    before_hash = _sha256(DEFAULT_INPUT_CSV)

    result = run_export_pipeline(output_dir=tmp_path)

    after_hash = _sha256(DEFAULT_INPUT_CSV)
    assert before_hash == after_hash

    assert result.total_messages == 200
    assert result.selected_replies_count == 10
    assert result.approved_replies_count == 10
    assert result.rejected_replies_count == 0
    assert result.paths.xlsx_path.is_file()
    assert result.paths.csv_path.is_file()
    assert result.paths.submission_csv_path.is_file()
    assert result.paths.cost_csv_path.is_file()
    assert result.paths.summary_txt_path.is_file()

    # Verify Excel workbook contains all 4 worksheets
    wb = openpyxl.load_workbook(result.paths.xlsx_path)
    assert wb.sheetnames == [
        SHEET_SUPPORT_INBOX,
        SHEET_INTENT_SUMMARY,
        SHEET_REPLY_REVIEW,
        SHEET_API_COST_REPORT,
    ]

    # Verify Sheet 1: Support Inbox
    df_inbox = pd.read_excel(
        result.paths.xlsx_path,
        sheet_name=SHEET_SUPPORT_INBOX,
        keep_default_na=False,
    )
    assert list(df_inbox.columns) == [
        "message_id",
        "received_at",
        "message",
        "intent",
        "draft_reply",
        "reply_status",
    ]
    assert len(df_inbox) == 200
    assert df_inbox["message_id"].nunique() == 200

    with DEFAULT_INPUT_CSV.open("r", encoding="utf-8", newline="") as handle:
        original_rows = list(csv.DictReader(handle))
    assert list(df_inbox["message_id"]) == [row["message_id"] for row in original_rows]
    assert list(df_inbox["message"]) == [row["message"] for row in original_rows]

    non_blank_replies = df_inbox[df_inbox["draft_reply"].str.strip() != ""]
    blank_replies = df_inbox[df_inbox["draft_reply"].str.strip() == ""]
    assert len(non_blank_replies) == 10
    assert len(blank_replies) == 190
    assert all(non_blank_replies["reply_status"] == "approved")
    assert all(blank_replies["reply_status"] == "not_selected")

    # Verify Sheet 2: Intent Summary (8 intents + Total row)
    ws_intent = wb[SHEET_INTENT_SUMMARY]
    summary_intents = [ws_intent.cell(row=r, column=1).value for r in range(2, 10)]
    assert summary_intents == list(ALLOWED_INTENTS)
    summary_counts = [ws_intent.cell(row=r, column=2).value for r in range(2, 10)]
    summary_pcts = [ws_intent.cell(row=r, column=3).value for r in range(2, 10)]
    assert sum(summary_counts) == 200
    assert sum(summary_pcts) == pytest.approx(1.0)
    assert ws_intent.cell(row=10, column=1).value == "Total"
    assert ws_intent.cell(row=10, column=2).value == "=SUM(B2:B9)"

    # Verify Sheet 3: Reply Review
    ws_review = wb[SHEET_REPLY_REVIEW]
    assert [ws_review.cell(row=1, column=c).value for c in range(1, 7)] == [
        "message_id",
        "intent",
        "customer_message",
        "draft_reply",
        "word_count",
        "policy_status",
    ]
    review_statuses = [ws_review.cell(row=r, column=6).value for r in range(2, 12)]
    assert review_statuses == ["approved"] * 10
    assert ws_review.cell(row=12, column=1).value == "Total"

    # Verify Sheet 4: API Cost Report
    ws_cost = wb[SHEET_API_COST_REPORT]
    assert [ws_cost.cell(row=1, column=c).value for c in range(1, 17)] == [
        "model_name",
        "total_requests",
        "successful_requests",
        "failed_requests",
        "input_tokens",
        "output_tokens",
        "total_tokens",
        "input_cost_usd",
        "output_cost_usd",
        "total_cost_usd",
        "exchange_rate_usd_inr",
        "total_cost_inr",
        "cost_per_message_inr",
        "cost_per_1000_messages_inr",
        "pricing_tier",
        "pricing_effective_date",
    ]
    assert ws_cost.cell(row=2, column=5).value == "Unavailable"

    # Verify header styling and freeze panes
    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        assert ws.freeze_panes == "A2"
        assert ws.cell(row=1, column=1).fill.fgColor.rgb.endswith("1F4E78")
        assert ws.cell(row=1, column=1).font.color.rgb.endswith("FFFFFF")
        assert ws.cell(row=1, column=1).font.bold is True

    # Verify CSV export UTF-8 and columns
    with result.paths.csv_path.open("r", encoding="utf-8", newline="") as handle:
        csv_rows = list(csv.DictReader(handle))
    assert len(csv_rows) == 200
    assert list(csv_rows[0].keys()) == [
        "message_id",
        "received_at",
        "message",
        "intent",
        "draft_reply",
        "reply_status",
    ]

    # Verify final 3-column submission CSV
    with result.paths.submission_csv_path.open("r", encoding="utf-8", newline="") as handle:
        sub_rows = list(csv.DictReader(handle))
    assert len(sub_rows) == 200
    assert list(sub_rows[0].keys()) == ["message_id", "intent", "draft_reply"]
    assert [row["message_id"] for row in sub_rows] == [row["message_id"] for row in original_rows]
    assert sum(1 for row in sub_rows if row["draft_reply"].strip()) == 10
    assert sum(1 for row in sub_rows if row["draft_reply"] == "") == 190


def test_submission_csv_validator_rejects_bad_columns_and_counts(tmp_path: Path) -> None:
    bad_cols = tmp_path / "bad_cols.csv"
    bad_cols.write_text("message_id,intent\nM1,stop_messages\n", encoding="utf-8")
    with pytest.raises(ExportValidationError, match="exact columns"):
        validate_submission_csv(bad_cols, expected_ids=["M1"], expected_selected_count=1)

    wrong_count = tmp_path / "wrong_count.csv"
    wrong_count.write_text(
        "message_id,intent,draft_reply\nM1,stop_messages,\n",
        encoding="utf-8",
    )
    with pytest.raises(ExportValidationError, match="exactly 1 populated draft_reply"):
        validate_submission_csv(wrong_count, expected_ids=["M1"], expected_selected_count=1)


def test_intent_summary_includes_zero_count_intents_and_csv_multiline(tmp_path: Path) -> None:
    input_csv = tmp_path / "input.csv"
    with input_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["message_id", "received_at", "message"])
        writer.writerow(["M1", "2026-11-10 09:55", "Line 1, with comma\nLine 2"])
        writer.writerow(["M2", "2026-11-10 09:56", "STOP"])

    cls_csv = tmp_path / "classifications.csv"
    cls_csv.write_text(
        "message_id,intent\nM1,payment_failed\nM2,stop_messages\n",
        encoding="utf-8",
    )

    replies_csv = tmp_path / "draft_replies.csv"
    replies_csv.write_text(
        "message_id,intent,draft_reply\n"
        'M2,stop_messages,"You have been unsubscribed."\n',
        encoding="utf-8",
    )

    out_dir = tmp_path / "out"
    result = run_export_pipeline(
        input_csv_path=input_csv,
        classifications_csv_path=cls_csv,
        draft_replies_csv_path=replies_csv,
        output_dir=out_dir,
        expected_input_count=2,
    )
    assert result.intent_counts["payment_failed"] == 1
    assert result.intent_counts["stop_messages"] == 1
    assert result.intent_counts["refund_request"] == 0

    wb = openpyxl.load_workbook(result.paths.xlsx_path)
    ws_intent = wb[SHEET_INTENT_SUMMARY]
    assert [ws_intent.cell(row=r, column=1).value for r in range(2, 10)] == list(ALLOWED_INTENTS)

    # Verify multiline + comma text round-trips cleanly in Google Sheets CSV
    with result.paths.csv_path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["message"] == "Line 1, with comma\nLine 2"
    assert rows[0]["draft_reply"] == ""


def test_policy_failure_is_flagged_rejected_never_marked_approved(tmp_path: Path) -> None:
    input_csv = tmp_path / "input.csv"
    input_csv.write_text(
        "message_id,received_at,message\n"
        "M046,2026-11-02 15:31,\"Hi, 100% job guarantee hai na?\"\n",
        encoding="utf-8",
    )
    cls_csv = tmp_path / "classifications.csv"
    cls_csv.write_text("message_id,intent\nM046,job_guarantee_question\n", encoding="utf-8")

    bad_replies_csv = tmp_path / "bad_replies.csv"
    bad_replies_csv.write_text(
        "message_id,intent,draft_reply\n"
        'M046,job_guarantee_question,"We guarantee you 100% job placement!"\n',
        encoding="utf-8",
    )

    result = run_export_pipeline(
        input_csv_path=input_csv,
        classifications_csv_path=cls_csv,
        draft_replies_csv_path=bad_replies_csv,
        output_dir=tmp_path / "out",
        expected_input_count=1,
    )
    assert result.approved_replies_count == 0
    assert result.rejected_replies_count == 1

    wb = openpyxl.load_workbook(result.paths.xlsx_path)
    ws_review = wb[SHEET_REPLY_REVIEW]
    status = str(ws_review.cell(row=2, column=6).value)
    assert status.startswith("rejected:")
    assert ws_review.cell(row=2, column=6).fill.fgColor.rgb.endswith("FCE4D6")


def test_duplicate_ids_rejected_by_export(tmp_path: Path) -> None:
    input_csv = tmp_path / "input.csv"
    input_csv.write_text(
        "message_id,received_at,message\nM1,2026-11-10 09:55,STOP\n",
        encoding="utf-8",
    )
    cls_csv = tmp_path / "classifications.csv"
    cls_csv.write_text("message_id,intent\nM1,stop_messages\n", encoding="utf-8")

    dup_replies = tmp_path / "dup_replies.csv"
    dup_replies.write_text(
        "message_id,intent,draft_reply\n"
        'M1,stop_messages,"You have been unsubscribed."\n'
        'M1,stop_messages,"You have been unsubscribed."\n',
        encoding="utf-8",
    )
    with pytest.raises(ExportValidationError, match="Duplicate message_id"):
        run_export_pipeline(
            input_csv_path=input_csv,
            classifications_csv_path=cls_csv,
            draft_replies_csv_path=dup_replies,
            output_dir=tmp_path / "out",
            expected_input_count=1,
        )
