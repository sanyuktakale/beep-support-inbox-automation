"""Phase 5 export engine producing Excel, CSV, cost report, and summary outputs."""

from __future__ import annotations

import argparse
import csv
import logging
import math
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from src.config.settings import (
    ALLOWED_INTENTS,
    ALLOWED_INTENTS_SET,
    DEFAULT_INPUT_CSV,
    DEFAULT_OUTPUT_CSV,
    PROJECT_ROOT,
    configure_logging,
)
from src.export.cost_calculator import (
    DEFAULT_PRICING_CONFIG_PATH,
    DEFAULT_USAGE_LOG_PATH,
    APIUsageRecord,
    CostSummary,
    calculate_api_cost,
    estimate_cost_per_1000_messages,
    generate_cost_analysis_reports,
    load_usage_records,
)
from src.processing.csv_reader import read_support_messages
from src.replies.policy_validator import (
    DEFAULT_POLICY_PATH,
    count_words,
    load_reply_policy,
    validate_reply,
)
from src.replies.reply_generator import DEFAULT_REPLIES_OUTPUT_CSV, read_classifications_csv

logger = logging.getLogger(__name__)

DEFAULT_EXPORT_DIR: Path = PROJECT_ROOT / "data" / "output"
DEFAULT_XLSX_PATH: Path = DEFAULT_EXPORT_DIR / "support_results.xlsx"
DEFAULT_CSV_PATH: Path = DEFAULT_EXPORT_DIR / "support_results.csv"
DEFAULT_BEEP_SUBMISSION_CSV_PATH: Path = DEFAULT_EXPORT_DIR / "beep_submission.csv"
DEFAULT_COST_CSV_PATH: Path = DEFAULT_EXPORT_DIR / "cost_report.csv"
DEFAULT_SUMMARY_TXT_PATH: Path = DEFAULT_EXPORT_DIR / "phase5_summary.txt"

SHEET_SUPPORT_INBOX = "Support Inbox"
SHEET_INTENT_SUMMARY = "Intent Summary"
SHEET_REPLY_REVIEW = "Reply Review"
SHEET_API_COST_REPORT = "API Cost Report"

_HEADER_FILL = PatternFill(fill_type="solid", fgColor="1F4E78")
_HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
_BODY_FONT = Font(name="Calibri", size=11, color="111111")
_TOTAL_FONT = Font(name="Calibri", size=11, bold=True, color="111111")
_TOTAL_FILL = PatternFill(fill_type="solid", fgColor="D9E1F2")
_APPROVED_FILL = PatternFill(fill_type="solid", fgColor="E2EFDA")
_APPROVED_FONT = Font(name="Calibri", size=11, bold=True, color="274E13")
_REJECTED_FILL = PatternFill(fill_type="solid", fgColor="FCE4D6")
_REJECTED_FONT = Font(name="Calibri", size=11, bold=True, color="9C0006")
_NOT_SELECTED_FILL = PatternFill(fill_type="solid", fgColor="F2F2F2")
_NOT_SELECTED_FONT = Font(name="Calibri", size=11, color="595959")
_THIN_BORDER = Border(
    left=Side(style="thin", color="D9D9D9"),
    right=Side(style="thin", color="D9D9D9"),
    top=Side(style="thin", color="D9D9D9"),
    bottom=Side(style="thin", color="D9D9D9"),
)


class ExportValidationError(ValueError):
    """Raised when Phase 1-4 inputs are inconsistent or fail Phase 5 export checks."""


@dataclass(frozen=True)
class ExportPaths:
    """Output file paths produced by Phase 5."""

    xlsx_path: Path
    csv_path: Path
    submission_csv_path: Path
    beep_submission_csv_path: Path
    cost_csv_path: Path
    summary_txt_path: Path


@dataclass(frozen=True)
class ExportResult:
    """Structured summary of the completed Phase 5 export."""

    paths: ExportPaths
    total_messages: int
    selected_replies_count: int
    approved_replies_count: int
    rejected_replies_count: int
    intent_counts: dict[str, int]
    cost_summary: CostSummary


def read_draft_replies_csv(draft_replies_path: Path | str) -> list[dict[str, str]]:
    """Read Phase 4 draft replies CSV (message_id, intent, draft_reply) preserving order."""
    path = Path(draft_replies_path)
    if not path.is_file():
        raise FileNotFoundError(f"Phase 4 draft replies file not found: {path}")

    records: list[dict[str, str]] = []
    seen_ids: set[str] = set()

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ExportValidationError(f"Draft replies CSV is empty: {path}")

        required = ("message_id", "intent", "draft_reply")
        missing = [col for col in required if col not in reader.fieldnames]
        if missing:
            raise ExportValidationError(
                f"Draft replies CSV missing required columns {missing}: {path}"
            )

        for row_num, row in enumerate(reader, start=2):
            if None in row:
                raise ExportValidationError(
                    f"Draft replies CSV row {row_num} has unexpected extra columns"
                )
            msg_id = (row.get("message_id") or "").strip()
            intent = (row.get("intent") or "").strip()
            draft_reply = (row.get("draft_reply") or "").strip()

            if not msg_id:
                raise ExportValidationError(f"Draft replies CSV row {row_num} has empty message_id")
            if msg_id in seen_ids:
                raise ExportValidationError(
                    f"Duplicate message_id {msg_id!r} found in draft replies CSV"
                )
            seen_ids.add(msg_id)
            if intent not in ALLOWED_INTENTS_SET:
                raise ExportValidationError(
                    f"Invalid intent {intent!r} for message_id={msg_id!r} in draft replies CSV"
                )
            if not draft_reply:
                raise ExportValidationError(
                    f"Empty draft_reply for message_id={msg_id!r} in draft replies CSV"
                )

            records.append(
                {
                    "message_id": msg_id,
                    "intent": intent,
                    "draft_reply": draft_reply,
                }
            )

    if not records:
        raise ExportValidationError(f"Draft replies CSV contains zero rows: {path}")
    return records


def _style_header_row(ws: Worksheet, num_cols: int) -> None:
    ws.row_dimensions[1].height = 24
    for col_idx in range(1, num_cols + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = _THIN_BORDER


def _apply_column_widths_and_wrap(
    ws: Worksheet,
    *,
    max_row: int,
    num_cols: int,
    wrapped_cols: set[int],
    fixed_widths: dict[int, int] | None = None,
) -> None:
    fixed = fixed_widths or {}
    for col_idx in range(1, num_cols + 1):
        col_letter = get_column_letter(col_idx)
        if col_idx in fixed:
            ws.column_dimensions[col_letter].width = fixed[col_idx]
            continue
        max_len = 0
        for row_idx in range(1, max_row + 1):
            val = ws.cell(row=row_idx, column=col_idx).value
            if val is not None:
                text = str(val)
                longest_line = max((len(line) for line in text.splitlines()), default=0)
                max_len = max(max_len, longest_line)
        ws.column_dimensions[col_letter].width = min(max(max_len + 4, 14), 45)

    for row_idx in range(2, max_row + 1):
        max_lines = 1
        for col_idx in range(1, num_cols + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            cell.font = _BODY_FONT
            cell.border = _THIN_BORDER
            should_wrap = col_idx in wrapped_cols
            cell.alignment = Alignment(
                horizontal="left" if should_wrap or col_idx in {1, 2, 4} else "right",
                vertical="top" if should_wrap else "center",
                wrap_text=should_wrap,
            )
            if should_wrap and cell.value:
                col_width = ws.column_dimensions[get_column_letter(col_idx)].width or 40
                usable_width = max(int(col_width) - 3, 15)
                text = str(cell.value)
                lines = sum(
                    max(1, math.ceil(len(line) / usable_width))
                    for line in text.splitlines()
                )
                max_lines = max(max_lines, lines)
        if max_lines > 1:
            ws.row_dimensions[row_idx].height = max(20, max_lines * 15 + 6)
        else:
            ws.row_dimensions[row_idx].height = 20


def _format_support_inbox_sheet(ws: Worksheet, num_rows: int) -> None:
    num_cols = 6
    _style_header_row(ws, num_cols)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:F{num_rows + 1}"
    _apply_column_widths_and_wrap(
        ws,
        max_row=num_rows + 1,
        num_cols=num_cols,
        wrapped_cols={3, 5},
        fixed_widths={1: 14, 2: 19, 3: 48, 4: 25, 5: 52, 6: 16},
    )

    for row_idx in range(2, num_rows + 2):
        status_cell = ws.cell(row=row_idx, column=6)
        status_val = str(status_cell.value or "")
        status_cell.alignment = Alignment(horizontal="center", vertical="center")
        if status_val == "approved":
            status_cell.fill = _APPROVED_FILL
            status_cell.font = _APPROVED_FONT
        elif status_val.startswith("rejected"):
            status_cell.fill = _REJECTED_FILL
            status_cell.font = _REJECTED_FONT
            for col_idx in range(1, num_cols + 1):
                ws.cell(row=row_idx, column=col_idx).fill = _REJECTED_FILL
        else:
            status_cell.fill = _NOT_SELECTED_FILL
            status_cell.font = _NOT_SELECTED_FONT

    status_range = f"F2:F{num_rows + 1}"
    ws.conditional_formatting.add(
        status_range,
        CellIsRule(operator="equal", formula=['"approved"'], fill=_APPROVED_FILL, font=_APPROVED_FONT),
    )
    ws.conditional_formatting.add(
        status_range,
        CellIsRule(operator="equal", formula=['"rejected"'], fill=_REJECTED_FILL, font=_REJECTED_FONT),
    )
    ws.conditional_formatting.add(
        status_range,
        CellIsRule(
            operator="equal",
            formula=['"not_selected"'],
            fill=_NOT_SELECTED_FILL,
            font=_NOT_SELECTED_FONT,
        ),
    )


def _format_intent_summary_sheet(ws: Worksheet, num_rows: int) -> None:
    num_cols = 3
    _style_header_row(ws, num_cols)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:C{num_rows + 1}"
    _apply_column_widths_and_wrap(
        ws,
        max_row=num_rows + 1,
        num_cols=num_cols,
        wrapped_cols=set(),
        fixed_widths={1: 28, 2: 18, 3: 16},
    )

    for row_idx in range(2, num_rows + 2):
        ws.cell(row=row_idx, column=1).alignment = Alignment(horizontal="left", vertical="center")
        count_cell = ws.cell(row=row_idx, column=2)
        count_cell.number_format = "#,##0"
        count_cell.alignment = Alignment(horizontal="right", vertical="center")
        pct_cell = ws.cell(row=row_idx, column=3)
        pct_cell.number_format = "0.0%"
        pct_cell.alignment = Alignment(horizontal="right", vertical="center")

    total_row = num_rows + 2
    ws.row_dimensions[total_row].height = 22
    ws.cell(row=total_row, column=1, value="Total")
    ws.cell(row=total_row, column=2, value=f"=SUM(B2:B{num_rows + 1})")
    ws.cell(row=total_row, column=3, value=f"=SUM(C2:C{num_rows + 1})")

    for col_idx in range(1, num_cols + 1):
        cell = ws.cell(row=total_row, column=col_idx)
        cell.fill = _TOTAL_FILL
        cell.font = _TOTAL_FONT
        cell.border = _THIN_BORDER
    ws.cell(row=total_row, column=1).alignment = Alignment(horizontal="left", vertical="center")
    ws.cell(row=total_row, column=2).number_format = "#,##0"
    ws.cell(row=total_row, column=2).alignment = Alignment(horizontal="right", vertical="center")
    ws.cell(row=total_row, column=3).number_format = "0.0%"
    ws.cell(row=total_row, column=3).alignment = Alignment(horizontal="right", vertical="center")


def _format_reply_review_sheet(
    ws: Worksheet, num_rows: int, approved_count: int
) -> None:
    num_cols = 6
    _style_header_row(ws, num_cols)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:F{num_rows + 1}"
    _apply_column_widths_and_wrap(
        ws,
        max_row=num_rows + 1,
        num_cols=num_cols,
        wrapped_cols={3, 4, 6},
        fixed_widths={1: 14, 2: 25, 3: 44, 4: 54, 5: 14, 6: 24},
    )

    for row_idx in range(2, num_rows + 2):
        wc_cell = ws.cell(row=row_idx, column=5)
        wc_cell.number_format = "#,##0"
        wc_cell.alignment = Alignment(horizontal="right", vertical="top")

        status_cell = ws.cell(row=row_idx, column=6)
        status_val = str(status_cell.value or "")
        status_cell.alignment = Alignment(horizontal="center", vertical="top", wrap_text=True)
        if status_val == "approved":
            status_cell.fill = _APPROVED_FILL
            status_cell.font = _APPROVED_FONT
        else:
            status_cell.fill = _REJECTED_FILL
            status_cell.font = _REJECTED_FONT
            for col_idx in range(1, num_cols + 1):
                ws.cell(row=row_idx, column=col_idx).fill = _REJECTED_FILL

    ws.conditional_formatting.add(
        f"F2:F{num_rows + 1}",
        CellIsRule(operator="equal", formula=['"approved"'], fill=_APPROVED_FILL, font=_APPROVED_FONT),
    )
    ws.conditional_formatting.add(
        f"F2:F{num_rows + 1}",
        CellIsRule(operator="notEqual", formula=['"approved"'], fill=_REJECTED_FILL, font=_REJECTED_FONT),
    )

    total_row = num_rows + 2
    ws.row_dimensions[total_row].height = 22
    ws.cell(row=total_row, column=1, value="Total")
    ws.cell(row=total_row, column=2, value=f"{num_rows} selected")
    ws.cell(row=total_row, column=3, value="")
    ws.cell(row=total_row, column=4, value="Total / Approved Summary")
    ws.cell(row=total_row, column=5, value=f"=SUM(E2:E{num_rows + 1})")
    ws.cell(row=total_row, column=6, value=f"{approved_count} of {num_rows} approved")
    for col_idx in range(1, num_cols + 1):
        cell = ws.cell(row=total_row, column=col_idx)
        cell.fill = _TOTAL_FILL
        cell.font = _TOTAL_FONT
        cell.border = _THIN_BORDER
    ws.cell(row=total_row, column=5).number_format = "#,##0"
    ws.cell(row=total_row, column=5).alignment = Alignment(horizontal="right", vertical="center")
    ws.cell(row=total_row, column=6).alignment = Alignment(horizontal="center", vertical="center")


def _format_api_cost_sheet(ws: Worksheet, num_rows: int, cost_summary: CostSummary) -> None:
    num_cols = 16
    _style_header_row(ws, num_cols)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:P{num_rows + 1}"
    _apply_column_widths_and_wrap(
        ws,
        max_row=num_rows + 1,
        num_cols=num_cols,
        wrapped_cols=set(),
        fixed_widths={
            1: 20,
            2: 16,
            3: 20,
            4: 16,
            5: 15,
            6: 15,
            7: 15,
            8: 16,
            9: 16,
            10: 16,
            11: 22,
            12: 16,
            13: 22,
            14: 26,
            15: 22,
            16: 22,
        },
    )

    int_cols = {2, 3, 4, 5, 6, 7}
    usd_cols = {8, 9, 10}
    inr_cols = {12, 13, 14}

    for row_idx in range(2, num_rows + 2):
        for col_idx in range(1, num_cols + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            if isinstance(cell.value, (int, float)):
                cell.alignment = Alignment(horizontal="right", vertical="center")
                if col_idx in int_cols:
                    cell.number_format = "#,##0"
                elif col_idx in usd_cols:
                    cell.number_format = "$#,##0.000000"
                elif col_idx == 11:
                    cell.number_format = "#,##0.0000"
                elif col_idx in inr_cols:
                    cell.number_format = "₹#,##0.0000"
            else:
                cell.alignment = Alignment(
                    horizontal="center" if col_idx not in {1, 15, 16} else "left",
                    vertical="center",
                )

    note_start = num_rows + 3
    notes = [
        ("Usage Status", cost_summary.usage_status),
        ("Pricing Source", cost_summary.pricing_source),
        (
            "Exchange Rate Source",
            f"{cost_summary.exchange_rate_source} (effective {cost_summary.exchange_rate_effective_date})",
        ),
    ]
    if cost_summary.limitation_note:
        notes.append(("Note / Limitation", cost_summary.limitation_note))

    for offset, (label, value) in enumerate(notes):
        row_idx = note_start + offset
        label_cell = ws.cell(row=row_idx, column=1, value=label)
        label_cell.font = _TOTAL_FONT
        label_cell.alignment = Alignment(horizontal="left", vertical="center")
        val_cell = ws.cell(row=row_idx, column=2, value=value)
        val_cell.font = _BODY_FONT
        val_cell.alignment = Alignment(horizontal="left", vertical="center")


def _build_summary_text(
    *,
    total_messages: int,
    intent_counts: dict[str, int],
    selected_count: int,
    approved_count: int,
    rejected_count: int,
    cost_summary: CostSummary,
    paths: ExportPaths,
) -> str:
    lines: list[str] = [
        "PHASE 5 EXPORT & API COST SUMMARY",
        "=" * 40,
        f"Total customer messages exported: {total_messages}",
        f"Selected draft replies exported: {selected_count}",
        f"Approved replies (policy passed): {approved_count}",
        f"Rejected replies (policy failed): {rejected_count}",
        "",
        "Intent Distribution:",
    ]
    for intent in ALLOWED_INTENTS:
        count = intent_counts.get(intent, 0)
        pct = (count / total_messages * 100.0) if total_messages > 0 else 0.0
        lines.append(f"  - {intent}: {count} ({pct:.1f}%)")

    lines.extend(
        [
            "",
            f"API Cost Report (model={cost_summary.model_name}, usage_status={cost_summary.usage_status}):",
            f"  Pricing source: {cost_summary.pricing_source}",
            (
                f"  Exchange rate source: {cost_summary.exchange_rate_source} "
                f"(effective {cost_summary.exchange_rate_effective_date})"
            ),
        ]
    )
    for row in cost_summary.rows:
        exported = row.to_export_dict()
        lines.append(
            f"  - {exported['pricing_tier']} (effective {exported['pricing_effective_date']}): "
            f"requests={exported['total_requests']} (ok={exported['successful_requests']}, "
            f"failed={exported['failed_requests']}), "
            f"input_tokens={exported['input_tokens']}, output_tokens={exported['output_tokens']}, "
            f"total_tokens={exported['total_tokens']}, "
            f"total_cost_usd={exported['total_cost_usd']}, "
            f"rate_usd_inr={exported['exchange_rate_usd_inr']}, "
            f"total_cost_inr={exported['total_cost_inr']}, "
            f"cost_per_message_inr={exported['cost_per_message_inr']}, "
            f"cost_per_1000_messages_inr={exported['cost_per_1000_messages_inr']}"
        )

    if cost_summary.limitation_note:
        lines.extend(["", f"Limitation: {cost_summary.limitation_note}"])

    # Provide reproducible scenario modeling per 1,000 messages without fabricating usage.
    scenario_rates = (0.01, 0.05, 0.10, 1.00)
    scenario_lines = []
    for rate in scenario_rates:
        est = estimate_cost_per_1000_messages(
            ai_fallback_rate=rate,
            avg_input_tokens_per_call=350,
            avg_output_tokens_per_call=20,
            model_name=cost_summary.model_name,
            usd_to_inr_override=cost_summary.rows[0].exchange_rate_usd_inr,
        )
        scenario_lines.append(
            f"  - {rate * 100:g}% AI fallback ({int(round(est.ai_calls_per_1000_messages))} calls/1,000 msgs): "
            f"free=USD 0.00, paid=USD {est.paid_tier_cost_usd:.6f} (INR {est.paid_tier_cost_inr:.4f})"
        )

    actual_requests = cost_summary.rows[0].total_requests
    actual_cost_line = (
        f"Actual Run: messages={total_messages}, gemini_requests=0, gemini_api_charges=USD 0.00, "
        "token_usage=Not applicable / unavailable (0 API calls), "
        "actual_cost_per_1000_messages=USD 0.00 (excludes infrastructure, dev, and hosting costs)."
        if actual_requests == 0
        else f"Actual Run: messages={total_messages}, gemini_requests={actual_requests}, "
        f"usage_status={cost_summary.usage_status}."
    )

    lines.extend(
        [
            "",
            actual_cost_line,
            "",
            "Reproducible Scenario Cost per 1,000 Messages (Hypothetical Estimates, NOT Actual Charges):",
            "  Assumptions: 350 input tokens/call, 20 output tokens/call, "
            f"rate={cost_summary.rows[0].exchange_rate_usd_inr} INR/USD",
            *scenario_lines,
            "",
            "Output Files:",
            f"  - Beep submission CSV:   {paths.beep_submission_csv_path}",
            f"  - Excel workbook:        {paths.xlsx_path}",
            f"  - Full inbox CSV:        {paths.csv_path}",
            f"  - 3-col submission CSV:  {paths.submission_csv_path}",
            f"  - Cost report CSV:       {paths.cost_csv_path}",
            f"  - Cost scenarios CSV:    {paths.cost_csv_path.parent / 'cost_scenarios.csv'}",
            f"  - Cost analysis MD:      {paths.cost_csv_path.parent / 'cost_analysis.md'}",
            f"  - Summary text:          {paths.summary_txt_path}",
            "",
            "Google Sheets Import Instructions (no credentials or auto-upload required):",
            "  Option A (3-Col Beep Submission CSV): Open Google Sheets -> File -> Import -> Upload -> "
            "select data/output/beep_submission.csv -> Separator type: Detect automatically -> Import data.",
            "  Option B (Excel): Upload data/output/support_results.xlsx to Google Drive -> "
            "Right-click -> Open with Google Sheets (preserves all 4 tabs and formatting).",
        ]
    )
    return "\n".join(lines) + "\n"


def validate_submission_csv(
    submission_csv_path: Path | str,
    *,
    expected_ids: Sequence[str],
    expected_selected_count: int,
    messages_by_id: dict[str, object] | None = None,
    enforce_policy: bool = True,
) -> None:
    """Validate the final 3-column Google Sheets submission CSV strictly."""
    path = Path(submission_csv_path)
    if not path.is_file():
        raise ExportValidationError(f"Submission CSV not found: {path}")

    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != ["message_id", "intent", "draft_reply"]:
            raise ExportValidationError(
                f"Submission CSV must have exact columns ['message_id', 'intent', 'draft_reply'], "
                f"found {reader.fieldnames}"
            )
        rows = list(reader)

    if len(rows) != len(expected_ids):
        raise ExportValidationError(
            f"Submission CSV row count mismatch: expected {len(expected_ids)}, got {len(rows)}"
        )

    actual_ids = [row["message_id"] for row in rows]
    if actual_ids != list(expected_ids):
        raise ExportValidationError("Submission CSV message_id ordering does not match input CSV")
    if len(set(actual_ids)) != len(actual_ids):
        raise ExportValidationError("Submission CSV contains duplicate message_ids")

    non_blank_count = 0
    for row in rows:
        if row["intent"] not in ALLOWED_INTENTS_SET:
            raise ExportValidationError(
                f"Submission CSV has invalid intent {row['intent']!r} for {row['message_id']!r}"
            )
        if row["draft_reply"].strip():
            non_blank_count += 1
            if enforce_policy and messages_by_id is not None and row["message_id"] in messages_by_id:
                msg_obj = messages_by_id[row["message_id"]]
                customer_text = getattr(msg_obj, "message", "")
                res = validate_reply(
                    message_id=row["message_id"],
                    intent=row["intent"],
                    draft_reply=row["draft_reply"],
                    customer_message=customer_text,
                )
                if not res.is_valid:
                    raise ExportValidationError(
                        f"Submission CSV reply failed policy check for {row['message_id']}: "
                        + "; ".join(res.reasons)
                    )

    if non_blank_count != expected_selected_count:
        raise ExportValidationError(
            f"Submission CSV must have exactly {expected_selected_count} populated draft_reply "
            f"values, found {non_blank_count}"
        )


@dataclass(frozen=True)
class BeepSubmissionResult:
    """Validated summary of the generated official Beep 3-column submission CSV."""

    output_path: Path
    total_rows: int
    populated_replies_count: int
    blank_replies_count: int


def export_beep_submission_csv(
    *,
    input_csv_path: Path = DEFAULT_INPUT_CSV,
    classifications_csv_path: Path = DEFAULT_OUTPUT_CSV,
    draft_replies_csv_path: Path = DEFAULT_REPLIES_OUTPUT_CSV,
    policy_path: Path = DEFAULT_POLICY_PATH,
    output_path: Path = DEFAULT_BEEP_SUBMISSION_CSV_PATH,
    expected_input_count: int | None = 200,
    expected_selected_count: int = 10,
) -> BeepSubmissionResult:
    """Generate and strictly validate data/output/beep_submission.csv.

    Joins classifications and draft replies strictly by message_id (never by row position),
    preserves exact input message ordering, enforces policy validation on all populated
    replies, and writes exact columns: message_id, intent, draft_reply.
    """
    messages = read_support_messages(input_csv_path, expected_count=expected_input_count)
    classifications = read_classifications_csv(classifications_csv_path)
    draft_replies_list = read_draft_replies_csv(draft_replies_csv_path)
    policy = load_reply_policy(policy_path)

    if len(draft_replies_list) != expected_selected_count:
        raise ExportValidationError(
            f"Expected exactly {expected_selected_count} selected draft replies, "
            f"found {len(draft_replies_list)} in {draft_replies_csv_path}"
        )

    message_ids_in_order = [msg.message_id for msg in messages]
    message_id_set = set(message_ids_in_order)
    messages_by_id = {msg.message_id: msg for msg in messages}

    missing_cls = [mid for mid in message_ids_in_order if mid not in classifications]
    if missing_cls:
        raise ExportValidationError(
            f"Classifications missing for {len(missing_cls)} input message IDs: {missing_cls[:5]}"
        )
    extra_cls = [mid for mid in classifications if mid not in message_id_set]
    if extra_cls:
        raise ExportValidationError(
            f"Classifications contain unknown message IDs not in input CSV: {extra_cls[:5]}"
        )

    validated_drafts: dict[str, str] = {}
    for item in draft_replies_list:
        mid = item["message_id"]
        if mid not in messages_by_id:
            raise ExportValidationError(
                f"Selected draft reply references unknown message_id {mid!r} not in input CSV"
            )
        classified_intent = classifications[mid]
        if item["intent"] != classified_intent:
            raise ExportValidationError(
                f"Reply/classification intent mismatch for {mid!r}: "
                f"classification={classified_intent!r}, draft_reply={item['intent']!r}"
            )
        validation = validate_reply(
            message_id=mid,
            intent=classified_intent,
            draft_reply=item["draft_reply"],
            customer_message=messages_by_id[mid].message,
            policy=policy,
        )
        if not validation.is_valid:
            raise ExportValidationError(
                f"Draft reply for {mid!r} ({classified_intent}) failed policy validation: "
                + "; ".join(validation.reasons)
            )
        validated_drafts[mid] = item["draft_reply"]

    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["message_id", "intent", "draft_reply"])
        for msg in messages:
            writer.writerow(
                (
                    msg.message_id,
                    classifications[msg.message_id],
                    validated_drafts.get(msg.message_id, ""),
                )
            )

    validate_submission_csv(
        out_path,
        expected_ids=message_ids_in_order,
        expected_selected_count=expected_selected_count,
        messages_by_id=messages_by_id,
        enforce_policy=True,
    )

    total_rows = len(messages)
    populated = len(validated_drafts)
    blank = total_rows - populated
    logger.info(
        "Validated Beep submission CSV written to %s (rows=%d, populated=%d, blank=%d)",
        out_path,
        total_rows,
        populated,
        blank,
    )
    return BeepSubmissionResult(
        output_path=out_path,
        total_rows=total_rows,
        populated_replies_count=populated,
        blank_replies_count=blank,
    )


def run_export_pipeline(
    *,
    input_csv_path: Path = DEFAULT_INPUT_CSV,
    classifications_csv_path: Path = DEFAULT_OUTPUT_CSV,
    draft_replies_csv_path: Path = DEFAULT_REPLIES_OUTPUT_CSV,
    policy_path: Path = DEFAULT_POLICY_PATH,
    pricing_path: Path = DEFAULT_PRICING_CONFIG_PATH,
    usage_log_path: Path = DEFAULT_USAGE_LOG_PATH,
    usage_records: Sequence[APIUsageRecord] | None = None,
    output_dir: Path = DEFAULT_EXPORT_DIR,
    expected_input_count: int | None = 200,
    usd_to_inr_override: float | None = None,
) -> ExportResult:
    """Combine Phase 1-4 artifacts into Phase 5 Excel, CSV, cost report, and summary outputs."""
    messages = read_support_messages(input_csv_path, expected_count=expected_input_count)
    classifications = read_classifications_csv(classifications_csv_path)
    draft_replies_list = read_draft_replies_csv(draft_replies_csv_path)
    policy = load_reply_policy(policy_path)

    message_ids_in_order = [msg.message_id for msg in messages]
    message_id_set = set(message_ids_in_order)

    missing_cls = [mid for mid in message_ids_in_order if mid not in classifications]
    if missing_cls:
        raise ExportValidationError(
            f"Phase 3 classifications missing for {len(missing_cls)} input IDs: {missing_cls[:5]}"
        )
    extra_cls = [mid for mid in classifications if mid not in message_id_set]
    if extra_cls:
        raise ExportValidationError(
            f"Phase 3 classifications contain unknown message_ids not in input CSV: {extra_cls[:5]}"
        )

    messages_by_id = {msg.message_id: msg for msg in messages}
    drafts_by_id: dict[str, dict[str, str]] = {}
    review_rows: list[dict[str, object]] = []
    approved_count = 0
    rejected_count = 0

    for item in draft_replies_list:
        mid = item["message_id"]
        if mid not in messages_by_id:
            raise ExportValidationError(
                f"Draft reply references unknown message_id {mid!r} not in input CSV"
            )
        expected_intent = classifications[mid]
        if item["intent"] != expected_intent:
            raise ExportValidationError(
                f"Draft reply intent mismatch for {mid!r}: "
                f"Phase 3 has {expected_intent!r}, Phase 4 has {item['intent']!r}"
            )

        customer_message = messages_by_id[mid].message
        validation = validate_reply(
            message_id=mid,
            intent=expected_intent,
            draft_reply=item["draft_reply"],
            customer_message=customer_message,
            policy=policy,
        )
        if validation.is_valid:
            policy_status = "approved"
            reply_status = "approved"
            approved_count += 1
        else:
            policy_status = "rejected: " + "; ".join(validation.reasons)
            reply_status = "rejected"
            rejected_count += 1

        drafts_by_id[mid] = {
            "draft_reply": item["draft_reply"],
            "reply_status": reply_status,
        }
        review_rows.append(
            {
                "message_id": mid,
                "intent": expected_intent,
                "customer_message": customer_message,
                "draft_reply": item["draft_reply"],
                "word_count": count_words(item["draft_reply"]),
                "policy_status": policy_status,
            }
        )

    inbox_rows: list[dict[str, str]] = []
    for msg in messages:
        intent = classifications[msg.message_id]
        draft_info = drafts_by_id.get(msg.message_id)
        inbox_rows.append(
            {
                "message_id": msg.message_id,
                "received_at": msg.received_at,
                "message": msg.message,
                "intent": intent,
                "draft_reply": draft_info["draft_reply"] if draft_info else "",
                "reply_status": draft_info["reply_status"] if draft_info else "not_selected",
            }
        )

    total_messages = len(messages)
    raw_counts = Counter(classifications[mid] for mid in message_ids_in_order)
    intent_counts = {intent: raw_counts.get(intent, 0) for intent in ALLOWED_INTENTS}
    intent_summary_rows = [
        {
            "intent": intent,
            "message_count": intent_counts[intent],
            "percentage": (intent_counts[intent] / total_messages) if total_messages > 0 else 0.0,
        }
        for intent in ALLOWED_INTENTS
    ]

    resolved_usage = (
        list(usage_records)
        if usage_records is not None
        else load_usage_records(usage_log_path)
    )
    cost_summary = calculate_api_cost(
        resolved_usage,
        pricing_path=pricing_path,
        usd_to_inr_override=usd_to_inr_override,
    )
    cost_rows = [row.to_export_dict() for row in cost_summary.rows]

    df_inbox = pd.DataFrame(
        inbox_rows,
        columns=[
            "message_id",
            "received_at",
            "message",
            "intent",
            "draft_reply",
            "reply_status",
        ],
    )
    df_intent = pd.DataFrame(
        intent_summary_rows,
        columns=["intent", "message_count", "percentage"],
    )
    df_review = pd.DataFrame(
        review_rows,
        columns=[
            "message_id",
            "intent",
            "customer_message",
            "draft_reply",
            "word_count",
            "policy_status",
        ],
    )
    df_cost = pd.DataFrame(cost_rows)

    df_submission = df_inbox[["message_id", "intent", "draft_reply"]].copy()

    output_dir_path = Path(output_dir)
    output_dir_path.mkdir(parents=True, exist_ok=True)
    paths = ExportPaths(
        xlsx_path=output_dir_path / "support_results.xlsx",
        csv_path=output_dir_path / "support_results.csv",
        submission_csv_path=output_dir_path / "final_submission.csv",
        beep_submission_csv_path=output_dir_path / "beep_submission.csv",
        cost_csv_path=output_dir_path / "cost_report.csv",
        summary_txt_path=output_dir_path / "phase5_summary.txt",
    )

    df_inbox.to_csv(paths.csv_path, index=False, encoding="utf-8")
    df_submission.to_csv(paths.submission_csv_path, index=False, encoding="utf-8")
    validate_submission_csv(
        paths.submission_csv_path,
        expected_ids=message_ids_in_order,
        expected_selected_count=len(draft_replies_list),
        messages_by_id=messages_by_id,
        enforce_policy=(rejected_count == 0),
    )
    df_submission.to_csv(paths.beep_submission_csv_path, index=False, encoding="utf-8")
    validate_submission_csv(
        paths.beep_submission_csv_path,
        expected_ids=message_ids_in_order,
        expected_selected_count=len(draft_replies_list),
        messages_by_id=messages_by_id,
        enforce_policy=(rejected_count == 0),
    )
    df_cost.to_csv(paths.cost_csv_path, index=False, encoding="utf-8")
    generate_cost_analysis_reports(
        actual_messages_processed=total_messages,
        usage_records=resolved_usage,
        pricing_path=pricing_path,
        usd_to_inr_override=usd_to_inr_override,
        scenarios_csv_path=output_dir_path / "cost_scenarios.csv",
        analysis_md_path=output_dir_path / "cost_analysis.md",
    )

    with pd.ExcelWriter(paths.xlsx_path, engine="openpyxl") as writer:
        df_inbox.to_excel(writer, sheet_name=SHEET_SUPPORT_INBOX, index=False)
        df_intent.to_excel(writer, sheet_name=SHEET_INTENT_SUMMARY, index=False)
        df_review.to_excel(writer, sheet_name=SHEET_REPLY_REVIEW, index=False)
        df_cost.to_excel(writer, sheet_name=SHEET_API_COST_REPORT, index=False)

        wb = writer.book
        _format_support_inbox_sheet(wb[SHEET_SUPPORT_INBOX], len(df_inbox))
        _format_intent_summary_sheet(wb[SHEET_INTENT_SUMMARY], len(df_intent))
        _format_reply_review_sheet(wb[SHEET_REPLY_REVIEW], len(df_review), approved_count)
        _format_api_cost_sheet(wb[SHEET_API_COST_REPORT], len(df_cost), cost_summary)

    summary_text = _build_summary_text(
        total_messages=total_messages,
        intent_counts=intent_counts,
        selected_count=len(draft_replies_list),
        approved_count=approved_count,
        rejected_count=rejected_count,
        cost_summary=cost_summary,
        paths=paths,
    )
    paths.summary_txt_path.write_text(summary_text, encoding="utf-8")

    logger.info(
        "Phase 5 export complete: messages=%d selected_replies=%d approved=%d xlsx=%s",
        total_messages,
        len(draft_replies_list),
        approved_count,
        paths.xlsx_path,
    )
    return ExportResult(
        paths=paths,
        total_messages=total_messages,
        selected_replies_count=len(draft_replies_list),
        approved_replies_count=approved_count,
        rejected_replies_count=rejected_count,
        intent_counts=intent_counts,
        cost_summary=cost_summary,
    )


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run Phase 5 Excel, CSV, API cost report, and official Beep submission CSV export."
    )
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT_CSV)
    parser.add_argument("--classifications", type=Path, default=DEFAULT_OUTPUT_CSV)
    parser.add_argument("--replies", type=Path, default=DEFAULT_REPLIES_OUTPUT_CSV)
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY_PATH)
    parser.add_argument("--pricing", type=Path, default=DEFAULT_PRICING_CONFIG_PATH)
    parser.add_argument("--usage-log", type=Path, default=DEFAULT_USAGE_LOG_PATH)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_EXPORT_DIR)
    parser.add_argument(
        "--beep-only",
        action="store_true",
        help="Generate and validate only the 3-column official Beep submission CSV.",
    )
    parser.add_argument(
        "--beep-output",
        type=Path,
        default=DEFAULT_BEEP_SUBMISSION_CSV_PATH,
        help="Output path when using --beep-only (defaults to data/output/beep_submission.csv).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for Phase 5 export engine."""
    configure_logging("INFO")
    args = _build_arg_parser().parse_args(argv)
    try:
        if args.beep_only:
            beep_res = export_beep_submission_csv(
                input_csv_path=args.input,
                classifications_csv_path=args.classifications,
                draft_replies_csv_path=args.replies,
                policy_path=args.policy,
                output_path=args.beep_output,
            )
            print(
                f"Exported and validated {beep_res.total_rows} rows "
                f"({beep_res.populated_replies_count} populated, "
                f"{beep_res.blank_replies_count} blank) to {beep_res.output_path}"
            )
            return 0

        result = run_export_pipeline(
            input_csv_path=args.input,
            classifications_csv_path=args.classifications,
            draft_replies_csv_path=args.replies,
            policy_path=args.policy,
            pricing_path=args.pricing,
            usage_log_path=args.usage_log,
            output_dir=args.output_dir,
        )
    except (FileNotFoundError, ValueError) as exc:
        logger.error("Phase 5 export failed: %s", exc)
        return 1

    print(
        f"Exported {result.total_messages} messages and {result.approved_replies_count}/"
        f"{result.selected_replies_count} approved replies to {result.paths.xlsx_path}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
