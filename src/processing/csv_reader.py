"""CSV ingestion and strict validation for support inbox messages."""

from __future__ import annotations

import csv
import logging
from dataclasses import dataclass
from pathlib import Path

from src.config.settings import EXPECTED_RECORD_COUNT

logger = logging.getLogger(__name__)

REQUIRED_COLUMNS: tuple[str, ...] = ("message_id", "received_at", "message")


class CSVValidationError(ValueError):
    """Raised when the input CSV fails schema, content, or record-count validation."""


@dataclass(frozen=True)
class SupportMessage:
    """Validated support message record preserving original ID and message text."""

    message_id: str
    received_at: str
    message: str


def read_support_messages(
    csv_path: Path | str,
    *,
    expected_count: int | None = EXPECTED_RECORD_COUNT,
) -> list[SupportMessage]:
    """Read and validate support messages from a CSV file in original order.

    Args:
        csv_path: Path to the input CSV file.
        expected_count: Required exact row count (default 200). Pass None to skip
            exact count enforcement.

    Returns:
        Ordered list of validated SupportMessage objects.

    Raises:
        FileNotFoundError: If the CSV file does not exist.
        CSVValidationError: If columns, row values, uniqueness, or row count fail validation.
    """
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"Input CSV file not found: {path}")
    if not path.is_file():
        raise CSVValidationError(f"Input path is not a file: {path}")

    messages: list[SupportMessage] = []
    seen_ids: set[str] = set()

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise CSVValidationError(f"Input CSV is empty or missing header row: {path}")

        missing_columns = [col for col in REQUIRED_COLUMNS if col not in reader.fieldnames]
        if missing_columns:
            raise CSVValidationError(
                f"Input CSV is missing required columns {missing_columns}; "
                f"found {list(reader.fieldnames)}"
            )

        for row_number, row in enumerate(reader, start=2):
            if None in row:
                raise CSVValidationError(
                    f"Row {row_number} contains unexpected extra columns"
                )

            raw_id = row.get("message_id")
            raw_received_at = row.get("received_at")
            raw_message = row.get("message")

            if raw_id is None or not raw_id.strip():
                raise CSVValidationError(f"Row {row_number} has an empty message_id")
            if raw_received_at is None or not raw_received_at.strip():
                raise CSVValidationError(
                    f"Row {row_number} (message_id={raw_id!r}) has an empty received_at"
                )
            if raw_message is None or not raw_message.strip():
                raise CSVValidationError(
                    f"Row {row_number} (message_id={raw_id!r}) has empty message text"
                )

            normalized_id = raw_id.strip()
            if normalized_id in seen_ids:
                raise CSVValidationError(
                    f"Duplicate message_id detected at row {row_number}: {raw_id!r}"
                )
            seen_ids.add(normalized_id)

            messages.append(
                SupportMessage(
                    message_id=raw_id,
                    received_at=raw_received_at,
                    message=raw_message,
                )
            )

    if not messages:
        raise CSVValidationError(f"Input CSV contains zero data records: {path}")

    if expected_count is not None and len(messages) != expected_count:
        raise CSVValidationError(
            f"Expected exactly {expected_count} input records, found {len(messages)} in {path}"
        )

    logger.info("Validated %d support messages from %s", len(messages), path)
    return messages
