"""Pytest suite for Phase 5 API cost calculator."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from src.export.cost_calculator import (
    UNAVAILABLE_LABEL,
    APIUsageRecord,
    PricingConfigError,
    calculate_api_cost,
    estimate_cost_per_1000_messages,
    generate_cost_analysis_reports,
    load_pricing_config,
    main as cost_main,
)


def test_token_cost_and_usd_to_inr_calculations() -> None:
    records = [
        APIUsageRecord.from_gemini_response(
            request_id="req-1",
            model_name="gemini-2.5-flash",
            response_payload={
                "usageMetadata": {
                    "promptTokenCount": 500_000,
                    "candidatesTokenCount": 100_000,
                    "totalTokenCount": 600_000,
                }
            },
            success=True,
        )
    ]
    summary = calculate_api_cost(records, usd_to_inr_override=90.0)
    assert summary.usage_status == "available"
    assert summary.limitation_note is None

    free_row, paid_row = summary.rows
    assert free_row.pricing_tier == "free_tier_actual"
    assert free_row.total_cost_usd == 0.0
    assert free_row.total_cost_inr == 0.0
    assert free_row.cost_per_message_inr == 0.0

    # Paid tier: 500k input @ $0.30/1M = $0.15; 100k output @ $2.50/1M = $0.25 -> $0.40
    assert paid_row.pricing_tier == "paid_tier_estimate"
    assert paid_row.input_tokens == 500_000
    assert paid_row.output_tokens == 100_000
    assert paid_row.total_tokens == 600_000
    assert paid_row.input_cost_usd == pytest.approx(0.15)
    assert paid_row.output_cost_usd == pytest.approx(0.25)
    assert paid_row.total_cost_usd == pytest.approx(0.40)
    assert paid_row.exchange_rate_usd_inr == 90.0
    assert paid_row.total_cost_inr == pytest.approx(36.0)
    assert paid_row.cost_per_message_inr == pytest.approx(36.0)
    assert paid_row.cost_per_1000_messages_inr == pytest.approx(36_000.0)


def test_scenario_cost_per_1000_messages_reproducible() -> None:
    est_zero = estimate_cost_per_1000_messages(
        ai_fallback_rate=0.0,
        avg_input_tokens_per_call=350,
        avg_output_tokens_per_call=20,
        usd_to_inr_override=90.0,
    )
    assert est_zero.ai_calls_per_1000_messages == 0.0
    assert est_zero.paid_tier_cost_usd == 0.0
    assert est_zero.paid_tier_cost_inr == 0.0

    # 10% fallback = 100 calls per 1,000 msgs -> 35,000 input + 2,000 output tokens
    # Paid USD = 35,000/1M*0.30 + 2,000/1M*2.50 = 0.0105 + 0.0050 = 0.0155
    est_ten = estimate_cost_per_1000_messages(
        ai_fallback_rate=0.10,
        avg_input_tokens_per_call=350,
        avg_output_tokens_per_call=20,
        usd_to_inr_override=90.0,
    )
    assert est_ten.ai_calls_per_1000_messages == pytest.approx(100.0)
    assert est_ten.paid_tier_cost_usd == pytest.approx(0.0155)
    assert est_ten.paid_tier_cost_inr == pytest.approx(0.0155 * 90.0)
    assert est_ten.free_tier_cost_usd == 0.0

    with pytest.raises(ValueError, match="ai_fallback_rate"):
        estimate_cost_per_1000_messages(
            ai_fallback_rate=1.5,
            avg_input_tokens_per_call=100,
            avg_output_tokens_per_call=10,
        )


def test_multiple_request_aggregation_and_retry_deduplication() -> None:
    records = [
        APIUsageRecord("req-1", "gemini-2.5-flash", success=False, input_tokens=200, output_tokens=0, total_tokens=200),
        APIUsageRecord("req-1", "gemini-2.5-flash", success=True, input_tokens=250, output_tokens=50, total_tokens=300),
        APIUsageRecord("req-2", "gemini-2.5-flash", success=True, input_tokens=750, output_tokens=150, total_tokens=900),
    ]
    summary = calculate_api_cost(records, usd_to_inr_override=90.0)
    paid = summary.rows[1]
    assert paid.total_requests == 2
    assert paid.successful_requests == 2
    assert paid.failed_requests == 0
    assert paid.input_tokens == 1000
    assert paid.output_tokens == 200
    assert paid.total_tokens == 1200


def test_failed_requests_separated_and_safe_zero_division() -> None:
    records = [
        APIUsageRecord("req-fail-1", "gemini-2.5-flash", success=False, input_tokens=100, output_tokens=0, total_tokens=100),
        APIUsageRecord("req-fail-2", "gemini-2.5-flash", success=False, input_tokens=200, output_tokens=0, total_tokens=200),
    ]
    summary = calculate_api_cost(records, usd_to_inr_override=90.0)
    paid = summary.rows[1]
    assert paid.total_requests == 2
    assert paid.successful_requests == 0
    assert paid.failed_requests == 2
    assert paid.cost_per_message_inr is None
    assert paid.to_export_dict()["cost_per_message_inr"] == UNAVAILABLE_LABEL
    assert summary.limitation_note is not None


def test_zero_requests_marks_usage_unavailable_safely() -> None:
    summary = calculate_api_cost([])
    assert summary.usage_status == "unavailable"
    assert summary.limitation_note is not None
    for row in summary.rows:
        assert row.total_requests == 0
        assert row.successful_requests == 0
        assert row.failed_requests == 0
        assert row.input_tokens is None
        assert row.output_tokens is None
        assert row.total_cost_usd is None
        assert row.total_cost_inr is None
        assert row.cost_per_message_inr is None
        exported = row.to_export_dict()
        assert exported["input_tokens"] == UNAVAILABLE_LABEL
        assert exported["total_cost_inr"] == UNAVAILABLE_LABEL


def test_missing_token_metadata_not_treated_as_zero() -> None:
    records = [
        APIUsageRecord.from_gemini_response(
            request_id="req-no-meta",
            model_name="gemini-2.5-flash",
            response_payload={"candidates": [{"content": {"parts": [{"text": "{}"}]}}]},
            success=True,
        )
    ]
    summary = calculate_api_cost(records)
    assert summary.usage_status == "unavailable"
    assert summary.limitation_note is not None
    assert "missing" in summary.limitation_note.lower()
    assert summary.rows[1].input_tokens is None
    assert summary.rows[1].to_export_dict()["input_tokens"] == UNAVAILABLE_LABEL


def test_pricing_config_env_override_and_invalid_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("USD_TO_INR_RATE", "91.5")
    config = load_pricing_config()
    assert config.exchange_rate_usd_inr == 91.5
    assert "USD_TO_INR_RATE" in config.exchange_rate_source

    with pytest.raises(PricingConfigError, match="No pricing configured"):
        calculate_api_cost([], model_name="unknown-model")


def test_invalid_pricing_inputs_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(PricingConfigError, match="not found"):
        load_pricing_config(tmp_path / "missing_pricing.json")

    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not-json", encoding="utf-8")
    with pytest.raises(PricingConfigError, match="Invalid JSON"):
        load_pricing_config(bad_json)

    neg_rate_json = tmp_path / "neg_rate.json"
    neg_rate_json.write_text(
        json.dumps(
            {
                "default_model": "gemini-2.5-flash",
                "models": {
                    "gemini-2.5-flash": {
                        "free_tier": {"input_rate_per_1m_usd": 0.0, "output_rate_per_1m_usd": 0.0},
                        "paid_tier": {"input_rate_per_1m_usd": -0.30, "output_rate_per_1m_usd": 2.50},
                    }
                },
                "exchange_rate": {"usd_to_inr": 93.0},
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(PricingConfigError, match="non-negative"):
        load_pricing_config(neg_rate_json)

    monkeypatch.setenv("USD_TO_INR_RATE", "-10")
    with pytest.raises(PricingConfigError, match="must be positive"):
        load_pricing_config()

    monkeypatch.delenv("USD_TO_INR_RATE", raising=False)
    with pytest.raises(ValueError, match="non-negative"):
        estimate_cost_per_1000_messages(
            ai_fallback_rate=0.1,
            avg_input_tokens_per_call=-1,
            avg_output_tokens_per_call=20,
        )


def test_generate_cost_analysis_reports_separates_actual_and_scenarios(tmp_path: Path) -> None:
    scenarios_csv = tmp_path / "cost_scenarios.csv"
    analysis_md = tmp_path / "cost_analysis.md"

    assert (
        cost_main(
            [
                "--scenarios-csv",
                str(scenarios_csv),
                "--analysis-md",
                str(analysis_md),
            ]
        )
        == 0
    )
    assert scenarios_csv.is_file()
    assert analysis_md.is_file()

    with scenarios_csv.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))

    # 1 actual run + 4 hypothetical scenarios (1%, 5%, 10%, 100%)
    assert len(rows) == 5
    actual = rows[0]
    assert actual["scenario_type"] == "actual_run"
    assert actual["messages_processed"] == "200"
    assert actual["gemini_requests"] == "0"
    assert float(actual["total_cost_usd"]) == 0.0
    assert float(actual["cost_per_1000_messages_usd"]) == 0.0
    assert "Not applicable" in actual["input_tokens"]

    pcts = [float(r["fallback_percentage"]) for r in rows[1:]]
    assert pcts == [1.0, 5.0, 10.0, 100.0]
    assert all(r["scenario_type"] == "hypothetical_estimate" for r in rows[1:])

    md_text = analysis_md.read_text(encoding="utf-8")
    assert "Messages processed**: 200" in md_text
    assert "Gemini API requests**: 0" in md_text
    assert "Gemini API charges**: USD 0.00" in md_text
    assert "Not applicable / unavailable because no API calls were executed." in md_text
    assert "Infrastructure, engineering/development, local compute, and external hosting costs" in md_text
    assert "gemini-3.5-flash-lite" in md_text
    assert load_pricing_config().default_model == "gemini-3.5-flash-lite"
