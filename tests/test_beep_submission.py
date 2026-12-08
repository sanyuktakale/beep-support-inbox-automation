"""Comprehensive pytest suite for the official 3-column Beep submission CSV."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from src.config.settings import ALLOWED_INTENTS_SET, DEFAULT_INPUT_CSV, DEFAULT_OUTPUT_CSV
from src.export.exporter import (
    ExportValidationError,
    export_beep_submission_csv,
    main as exporter_main,
    run_export_pipeline,
)
from src.processing.csv_reader import CSVValidationError
from src.replies.policy_validator import count_words
from src.replies.reply_generator import DEFAULT_REPLIES_OUTPUT_CSV, ReplyInputError


def test_beep_submission_csv_exact_schema_200_rows_10_populated_190_blank(tmp_path: Path) -> None:
    out_csv = tmp_path / "beep_submission.csv"
    res = export_beep_submission_csv(output_path=out_csv)

    assert res.output_path == out_csv
    assert res.total_rows == 200
    assert res.populated_replies_count == 10
    assert res.blank_replies_count == 190

    with out_csv.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader)
        rows = list(reader)

    assert header == ["message_id", "intent", "draft_reply"]
    assert len(rows) == 200
    assert all(len(row) == 3 for row in rows)

    with DEFAULT_INPUT_CSV.open("r", encoding="utf-8", newline="") as handle:
        input_ids = [r["message_id"] for r in csv.DictReader(handle)]
    with DEFAULT_REPLIES_OUTPUT_CSV.open("r", encoding="utf-8", newline="") as handle:
        selected_replies = {r["message_id"]: r["draft_reply"] for r in csv.DictReader(handle)}

    assert [row[0] for row in rows] == input_ids
    assert all(row[1] in ALLOWED_INTENTS_SET for row in rows)

    populated = [(row[0], row[2]) for row in rows if row[2] != ""]
    blank = [row for row in rows if row[2] == ""]
    assert len(populated) == 10
    assert len(blank) == 190
    assert {mid for mid, _ in populated} == set(selected_replies)
    for mid, reply in populated:
        assert reply == selected_replies[mid]
        assert 0 < count_words(reply) < 60


def test_beep_submission_joins_by_message_id_even_when_inputs_shuffled(tmp_path: Path) -> None:
    # Reverse the order of classifications.csv and draft_replies_10.csv to prove join by ID.
    with DEFAULT_OUTPUT_CSV.open("r", encoding="utf-8", newline="") as handle:
        cls_rows = list(csv.DictReader(handle))
    shuffled_cls = tmp_path / "shuffled_cls.csv"
    with shuffled_cls.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["message_id", "intent"])
        writer.writeheader()
        writer.writerows(reversed(cls_rows))

    with DEFAULT_REPLIES_OUTPUT_CSV.open("r", encoding="utf-8", newline="") as handle:
        rep_rows = list(csv.DictReader(handle))
    shuffled_rep = tmp_path / "shuffled_rep.csv"
    with shuffled_rep.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["message_id", "intent", "draft_reply"])
        writer.writeheader()
        writer.writerows(reversed(rep_rows))

    out_csv = tmp_path / "beep_submission.csv"
    export_beep_submission_csv(
        classifications_csv_path=shuffled_cls,
        draft_replies_csv_path=shuffled_rep,
        output_path=out_csv,
    )

    with DEFAULT_INPUT_CSV.open("r", encoding="utf-8", newline="") as handle:
        input_ids = [r["message_id"] for r in csv.DictReader(handle)]
    with out_csv.open("r", encoding="utf-8", newline="") as handle:
        sub_rows = list(csv.DictReader(handle))

    expected_cls = {r["message_id"]: r["intent"] for r in cls_rows}
    expected_rep = {r["message_id"]: r["draft_reply"] for r in rep_rows}
    assert [r["message_id"] for r in sub_rows] == input_ids
    for row in sub_rows:
        assert row["intent"] == expected_cls[row["message_id"]]
        assert row["draft_reply"] == expected_rep.get(row["message_id"], "")


def test_beep_submission_rejects_duplicate_ids(tmp_path: Path) -> None:
    dup_input = tmp_path / "dup_in.csv"
    dup_input.write_text(
        "message_id,received_at,message\n"
        "M001,2026-11-10 09:55,STOP\n"
        "M001,2026-11-10 09:56,unsubscribe me\n",
        encoding="utf-8",
    )
    with pytest.raises(CSVValidationError, match="Duplicate message_id"):
        export_beep_submission_csv(
            input_csv_path=dup_input,
            output_path=tmp_path / "out.csv",
            expected_input_count=2,
            expected_selected_count=1,
        )

    dup_cls = tmp_path / "dup_cls.csv"
    dup_cls.write_text(
        "message_id,intent\nM001,stop_messages\nM001,stop_messages\n",
        encoding="utf-8",
    )
    with pytest.raises(ReplyInputError, match="Duplicate message_id"):
        export_beep_submission_csv(
            classifications_csv_path=dup_cls,
            output_path=tmp_path / "out.csv",
        )

    dup_rep = tmp_path / "dup_rep.csv"
    dup_rep.write_text(
        "message_id,intent,draft_reply\n"
        'M004,stop_messages,"Aapko unsubscribe kar diya gaya hai."\n'
        'M004,stop_messages,"Aapko unsubscribe kar diya gaya hai."\n',
        encoding="utf-8",
    )
    with pytest.raises(ExportValidationError, match="Duplicate message_id"):
        export_beep_submission_csv(
            draft_replies_csv_path=dup_rep,
            output_path=tmp_path / "out.csv",
            expected_selected_count=2,
        )


def test_beep_submission_rejects_missing_classification_and_invalid_intent(tmp_path: Path) -> None:
    with DEFAULT_OUTPUT_CSV.open("r", encoding="utf-8", newline="") as handle:
        cls_rows = list(csv.DictReader(handle))

    # Missing classification for last message
    missing_cls = tmp_path / "missing_cls.csv"
    with missing_cls.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["message_id", "intent"])
        writer.writeheader()
        writer.writerows(cls_rows[:-1])

    with pytest.raises(ExportValidationError, match="Classifications missing"):
        export_beep_submission_csv(
            classifications_csv_path=missing_cls,
            output_path=tmp_path / "out.csv",
        )

    # Invalid intent
    invalid_cls = tmp_path / "invalid_cls.csv"
    bad_rows = [dict(r) for r in cls_rows]
    bad_rows[0]["intent"] = "billing_unknown"
    with invalid_cls.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["message_id", "intent"])
        writer.writeheader()
        writer.writerows(bad_rows)

    with pytest.raises(ReplyInputError, match="Invalid intent"):
        export_beep_submission_csv(
            classifications_csv_path=invalid_cls,
            output_path=tmp_path / "out.csv",
        )


def test_beep_submission_rejects_mismatch_and_missing_selected_id(tmp_path: Path) -> None:
    with DEFAULT_REPLIES_OUTPUT_CSV.open("r", encoding="utf-8", newline="") as handle:
        rep_rows = list(csv.DictReader(handle))

    # Reply/classification intent mismatch
    mismatch_rep = tmp_path / "mismatch_rep.csv"
    mismatched = [dict(r) for r in rep_rows]
    mismatched[0]["intent"] = "refund_request"
    with mismatch_rep.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["message_id", "intent", "draft_reply"])
        writer.writeheader()
        writer.writerows(mismatched)

    with pytest.raises(ExportValidationError, match="intent mismatch"):
        export_beep_submission_csv(
            draft_replies_csv_path=mismatch_rep,
            output_path=tmp_path / "out.csv",
        )

    # Missing selected message ID in input dataset
    unknown_id_rep = tmp_path / "unknown_id_rep.csv"
    bad_id = [dict(r) for r in rep_rows]
    bad_id[0]["message_id"] = "M999"
    with unknown_id_rep.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["message_id", "intent", "draft_reply"])
        writer.writeheader()
        writer.writerows(bad_id)

    with pytest.raises(ExportValidationError, match="unknown message_id"):
        export_beep_submission_csv(
            draft_replies_csv_path=unknown_id_rep,
            output_path=tmp_path / "out.csv",
        )


def test_beep_submission_enforces_policy_word_count_and_no_emojis(tmp_path: Path) -> None:
    with DEFAULT_REPLIES_OUTPUT_CSV.open("r", encoding="utf-8", newline="") as handle:
        rep_rows = list(csv.DictReader(handle))

    # Emoji violation
    emoji_rep = tmp_path / "emoji_rep.csv"
    bad_emoji = [dict(r) for r in rep_rows]
    bad_emoji[0]["draft_reply"] = bad_emoji[0]["draft_reply"] + " 🙏"
    with emoji_rep.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["message_id", "intent", "draft_reply"])
        writer.writeheader()
        writer.writerows(bad_emoji)

    with pytest.raises(ExportValidationError, match="failed policy validation.*emoji"):
        export_beep_submission_csv(
            draft_replies_csv_path=emoji_rep,
            output_path=tmp_path / "out_emoji.csv",
        )
    assert not (tmp_path / "out_emoji.csv").exists()

    # >59 words violation
    long_rep = tmp_path / "long_rep.csv"
    bad_long = [dict(r) for r in rep_rows]
    bad_long[0]["draft_reply"] = bad_long[0]["draft_reply"] + " " + " ".join(["extra"] * 40)
    with long_rep.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["message_id", "intent", "draft_reply"])
        writer.writeheader()
        writer.writerows(bad_long)

    with pytest.raises(ExportValidationError, match="failed policy validation.*Word count"):
        export_beep_submission_csv(
            draft_replies_csv_path=long_rep,
            output_path=tmp_path / "out_long.csv",
        )


def test_beep_cli_and_existing_support_results_preserved(tmp_path: Path) -> None:
    beep_out = tmp_path / "beep_submission.csv"
    assert exporter_main(["--beep-only", "--beep-output", str(beep_out)]) == 0
    assert beep_out.is_file()

    export_dir = tmp_path / "all_exports"
    res = run_export_pipeline(output_dir=export_dir)
    assert res.paths.csv_path.is_file()
    assert res.paths.beep_submission_csv_path.is_file()
    assert res.paths.xlsx_path.is_file()

    # Verify support_results.csv still has all 6 columns and was NOT replaced
    with res.paths.csv_path.open("r", encoding="utf-8", newline="") as handle:
        sr_cols = list(csv.DictReader(handle))[0].keys()
    assert list(sr_cols) == [
        "message_id",
        "received_at",
        "message",
        "intent",
        "draft_reply",
        "reply_status",
    ]
