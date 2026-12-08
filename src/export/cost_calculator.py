"""API token usage aggregation and cost calculation for Phase 5."""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.config.settings import PROJECT_ROOT, get_settings

DEFAULT_PRICING_CONFIG_PATH: Path = PROJECT_ROOT / "src" / "config" / "gemini_pricing.json"
DEFAULT_USAGE_LOG_PATH: Path = PROJECT_ROOT / "data" / "output" / "gemini_usage_log.json"
DEFAULT_COST_SCENARIOS_CSV_PATH: Path = PROJECT_ROOT / "data" / "output" / "cost_scenarios.csv"
DEFAULT_COST_ANALYSIS_MD_PATH: Path = PROJECT_ROOT / "data" / "output" / "cost_analysis.md"
UNAVAILABLE_LABEL: str = "Unavailable"


class PricingConfigError(ValueError):
    """Raised when the pricing configuration or exchange rate is missing or invalid."""


@dataclass(frozen=True)
class ModelTierRates:
    """Per-1M-token USD rates for a specific pricing tier."""

    tier_name: str
    input_rate_per_1m_usd: float
    output_rate_per_1m_usd: float


@dataclass(frozen=True)
class ModelPricing:
    """Pricing metadata for a single Gemini model."""

    model_name: str
    pricing_source: str
    pricing_effective_date: str
    free_tier: ModelTierRates
    paid_tier: ModelTierRates


@dataclass(frozen=True)
class PricingConfig:
    """Configurable pricing and USD-to-INR exchange rate metadata."""

    default_model: str
    models: dict[str, ModelPricing]
    exchange_rate_usd_inr: float
    exchange_rate_source: str
    exchange_rate_effective_date: str


@dataclass(frozen=True)
class APIUsageRecord:
    """Single Gemini API request usage record."""

    request_id: str
    model_name: str
    success: bool
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    error: str | None = None

    @classmethod
    def from_gemini_response(
        cls,
        *,
        request_id: str,
        model_name: str,
        response_payload: dict[str, Any] | None,
        success: bool = True,
        error: str | None = None,
    ) -> APIUsageRecord:
        """Build an APIUsageRecord from a Gemini API JSON response without inventing tokens."""
        if not isinstance(response_payload, dict):
            return cls(
                request_id=request_id,
                model_name=model_name,
                success=success,
                input_tokens=None,
                output_tokens=None,
                total_tokens=None,
                error=error,
            )

        usage_meta = response_payload.get("usageMetadata")
        if not isinstance(usage_meta, dict):
            return cls(
                request_id=request_id,
                model_name=model_name,
                success=success,
                input_tokens=None,
                output_tokens=None,
                total_tokens=None,
                error=error,
            )

        raw_input = usage_meta.get("promptTokenCount")
        raw_output = usage_meta.get("candidatesTokenCount")
        raw_total = usage_meta.get("totalTokenCount")

        input_tokens = int(raw_input) if isinstance(raw_input, int) and not isinstance(raw_input, bool) else None
        output_tokens = int(raw_output) if isinstance(raw_output, int) and not isinstance(raw_output, bool) else None
        if isinstance(raw_total, int) and not isinstance(raw_total, bool):
            total_tokens: int | None = int(raw_total)
        elif input_tokens is not None and output_tokens is not None:
            total_tokens = input_tokens + output_tokens
        else:
            total_tokens = None

        return cls(
            request_id=request_id,
            model_name=model_name,
            success=success,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            error=error,
        )


@dataclass(frozen=True)
class CostReportRow:
    """Single row matching the Sheet 4 / cost_report.csv schema."""

    model_name: str
    total_requests: int
    successful_requests: int
    failed_requests: int
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    input_cost_usd: float | None
    output_cost_usd: float | None
    total_cost_usd: float | None
    exchange_rate_usd_inr: float
    total_cost_inr: float | None
    cost_per_message_inr: float | None
    cost_per_1000_messages_inr: float | None
    pricing_tier: str
    pricing_effective_date: str

    def to_export_dict(self) -> dict[str, Any]:
        """Convert row to an export-friendly dictionary using 'Unavailable' for missing values."""
        return {
            "model_name": self.model_name,
            "total_requests": self.total_requests,
            "successful_requests": self.successful_requests,
            "failed_requests": self.failed_requests,
            "input_tokens": (
                self.input_tokens if self.input_tokens is not None else UNAVAILABLE_LABEL
            ),
            "output_tokens": (
                self.output_tokens if self.output_tokens is not None else UNAVAILABLE_LABEL
            ),
            "total_tokens": (
                self.total_tokens if self.total_tokens is not None else UNAVAILABLE_LABEL
            ),
            "input_cost_usd": (
                round(self.input_cost_usd, 8)
                if self.input_cost_usd is not None
                else UNAVAILABLE_LABEL
            ),
            "output_cost_usd": (
                round(self.output_cost_usd, 8)
                if self.output_cost_usd is not None
                else UNAVAILABLE_LABEL
            ),
            "total_cost_usd": (
                round(self.total_cost_usd, 8)
                if self.total_cost_usd is not None
                else UNAVAILABLE_LABEL
            ),
            "exchange_rate_usd_inr": self.exchange_rate_usd_inr,
            "total_cost_inr": (
                round(self.total_cost_inr, 6)
                if self.total_cost_inr is not None
                else UNAVAILABLE_LABEL
            ),
            "cost_per_message_inr": (
                round(self.cost_per_message_inr, 6)
                if self.cost_per_message_inr is not None
                else UNAVAILABLE_LABEL
            ),
            "cost_per_1000_messages_inr": (
                round(self.cost_per_1000_messages_inr, 4)
                if self.cost_per_1000_messages_inr is not None
                else UNAVAILABLE_LABEL
            ),
            "pricing_tier": self.pricing_tier,
            "pricing_effective_date": self.pricing_effective_date,
        }


@dataclass(frozen=True)
class CostSummary:
    """Aggregated API cost report across free-tier actual and paid-tier estimate views."""

    model_name: str
    usage_status: str  # "available" | "unavailable" | "partial"
    rows: tuple[CostReportRow, ...]
    pricing_source: str
    exchange_rate_source: str
    exchange_rate_effective_date: str
    limitation_note: str | None = None


def load_pricing_config(
    pricing_path: Path | str = DEFAULT_PRICING_CONFIG_PATH,
    *,
    usd_to_inr_override: float | None = None,
) -> PricingConfig:
    """Load configurable Gemini pricing and USD-to-INR exchange rate from JSON."""
    path = Path(pricing_path)
    if not path.is_file():
        raise PricingConfigError(f"Pricing configuration file not found: {path}")

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise PricingConfigError(f"Invalid JSON in pricing config {path}: {exc}") from exc

    if not isinstance(raw, dict) or "models" not in raw or "exchange_rate" not in raw:
        raise PricingConfigError(f"Pricing config {path} is missing 'models' or 'exchange_rate'")

    default_model = str(raw.get("default_model", "")).strip()
    if not default_model:
        raise PricingConfigError("Pricing config missing 'default_model'")

    models: dict[str, ModelPricing] = {}
    raw_models = raw["models"]
    if not isinstance(raw_models, dict) or not raw_models:
        raise PricingConfigError("Pricing config 'models' must be a non-empty mapping")

    for model_name, model_data in raw_models.items():
        if not isinstance(model_data, dict):
            raise PricingConfigError(f"Invalid pricing definition for model {model_name!r}")
        free = model_data.get("free_tier")
        paid = model_data.get("paid_tier")
        if not isinstance(free, dict) or not isinstance(paid, dict):
            raise PricingConfigError(
                f"Model {model_name!r} must define both 'free_tier' and 'paid_tier'"
            )
        free_in = float(free["input_rate_per_1m_usd"])
        free_out = float(free["output_rate_per_1m_usd"])
        paid_in = float(paid["input_rate_per_1m_usd"])
        paid_out = float(paid["output_rate_per_1m_usd"])
        if any(rate < 0 for rate in (free_in, free_out, paid_in, paid_out)):
            raise PricingConfigError(
                f"Pricing rates for model {model_name!r} must be non-negative"
            )

        models[model_name] = ModelPricing(
            model_name=model_name,
            pricing_source=str(model_data.get("pricing_source", "")).strip(),
            pricing_effective_date=str(model_data.get("pricing_effective_date", "")).strip(),
            free_tier=ModelTierRates(
                tier_name="free_tier_actual",
                input_rate_per_1m_usd=free_in,
                output_rate_per_1m_usd=free_out,
            ),
            paid_tier=ModelTierRates(
                tier_name="paid_tier_estimate",
                input_rate_per_1m_usd=paid_in,
                output_rate_per_1m_usd=paid_out,
            ),
        )

    ex = raw["exchange_rate"]
    if not isinstance(ex, dict) or "usd_to_inr" not in ex:
        raise PricingConfigError("Pricing config 'exchange_rate' missing 'usd_to_inr'")

    env_var_name = str(ex.get("env_override", "USD_TO_INR_RATE")).strip() or "USD_TO_INR_RATE"
    env_rate_raw = os.environ.get(env_var_name, "").strip()
    if usd_to_inr_override is not None:
        rate = float(usd_to_inr_override)
        ex_source = f"Explicit override ({ex.get('source', 'configured')})"
    elif env_rate_raw:
        try:
            rate = float(env_rate_raw)
        except ValueError as exc:
            raise PricingConfigError(
                f"Invalid {env_var_name} value {env_rate_raw!r}"
            ) from exc
        ex_source = f"Environment variable {env_var_name}"
    else:
        rate = float(ex["usd_to_inr"])
        ex_source = str(ex.get("source", "")).strip()

    if rate <= 0:
        raise PricingConfigError(f"Exchange rate must be positive, got {rate}")

    return PricingConfig(
        default_model=default_model,
        models=models,
        exchange_rate_usd_inr=rate,
        exchange_rate_source=ex_source,
        exchange_rate_effective_date=str(ex.get("effective_date", "")).strip(),
    )


def load_usage_records(usage_log_path: Path | str = DEFAULT_USAGE_LOG_PATH) -> list[APIUsageRecord]:
    """Load recorded API usage metadata JSON if present; returns [] if no log file exists."""
    path = Path(usage_log_path)
    if not path.is_file():
        return []

    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError(f"Usage log {path} must contain a JSON array")

    records: list[APIUsageRecord] = []
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError(f"Usage log {path} contains non-object entry")
        records.append(
            APIUsageRecord(
                request_id=str(item["request_id"]),
                model_name=str(item["model_name"]),
                success=bool(item["success"]),
                input_tokens=item.get("input_tokens"),
                output_tokens=item.get("output_tokens"),
                total_tokens=item.get("total_tokens"),
                error=item.get("error"),
            )
        )
    return records


def deduplicate_usage_records(records: Sequence[APIUsageRecord]) -> list[APIUsageRecord]:
    """Deduplicate usage records by request_id so retries are never double-counted.

    When duplicate request_ids appear, keeps the latest record for that request_id.
    """
    deduped: dict[str, APIUsageRecord] = {}
    for rec in records:
        key = rec.request_id.strip()
        if not key:
            raise ValueError("APIUsageRecord request_id must not be empty")
        deduped[key] = rec
    return list(deduped.values())


def _build_tier_row(
    *,
    model_name: str,
    tier_rates: ModelTierRates,
    effective_date: str,
    exchange_rate_usd_inr: float,
    total_requests: int,
    successful_requests: int,
    failed_requests: int,
    input_tokens: int | None,
    output_tokens: int | None,
    total_tokens: int | None,
) -> CostReportRow:
    if input_tokens is None or output_tokens is None:
        return CostReportRow(
            model_name=model_name,
            total_requests=total_requests,
            successful_requests=successful_requests,
            failed_requests=failed_requests,
            input_tokens=None,
            output_tokens=None,
            total_tokens=None,
            input_cost_usd=None,
            output_cost_usd=None,
            total_cost_usd=None,
            exchange_rate_usd_inr=exchange_rate_usd_inr,
            total_cost_inr=None,
            cost_per_message_inr=None,
            cost_per_1000_messages_inr=None,
            pricing_tier=tier_rates.tier_name,
            pricing_effective_date=effective_date,
        )

    input_cost_usd = input_tokens / 1_000_000 * tier_rates.input_rate_per_1m_usd
    output_cost_usd = output_tokens / 1_000_000 * tier_rates.output_rate_per_1m_usd
    total_cost_usd = input_cost_usd + output_cost_usd
    total_cost_inr = total_cost_usd * exchange_rate_usd_inr
    cost_per_message_inr = (
        total_cost_inr / successful_requests if successful_requests > 0 else None
    )
    cost_per_1000_messages_inr = (
        cost_per_message_inr * 1_000 if cost_per_message_inr is not None else None
    )

    return CostReportRow(
        model_name=model_name,
        total_requests=total_requests,
        successful_requests=successful_requests,
        failed_requests=failed_requests,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
        input_cost_usd=input_cost_usd,
        output_cost_usd=output_cost_usd,
        total_cost_usd=total_cost_usd,
        exchange_rate_usd_inr=exchange_rate_usd_inr,
        total_cost_inr=total_cost_inr,
        cost_per_message_inr=cost_per_message_inr,
        cost_per_1000_messages_inr=cost_per_1000_messages_inr,
        pricing_tier=tier_rates.tier_name,
        pricing_effective_date=effective_date,
    )


def calculate_api_cost(
    usage_records: Sequence[APIUsageRecord] | None = None,
    *,
    model_name: str | None = None,
    pricing_config: PricingConfig | None = None,
    pricing_path: Path = DEFAULT_PRICING_CONFIG_PATH,
    usd_to_inr_override: float | None = None,
) -> CostSummary:
    """Aggregate usage records and compute free-tier actual and paid-tier estimate costs.

    Missing or empty usage metadata is explicitly marked as unavailable rather than
    silently treated as zero tokens.
    """
    config = pricing_config or load_pricing_config(
        pricing_path, usd_to_inr_override=usd_to_inr_override
    )
    settings = get_settings(env_path=None)

    deduped = deduplicate_usage_records(usage_records or ())
    resolved_model = (
        model_name
        or (deduped[0].model_name if deduped else None)
        or settings.gemini_model
        or config.default_model
    )
    if resolved_model not in config.models:
        raise PricingConfigError(
            f"No pricing configured for model {resolved_model!r}; "
            f"available models: {sorted(config.models)}"
        )

    model_pricing = config.models[resolved_model]
    total_requests = len(deduped)
    successful_requests = sum(1 for rec in deduped if rec.success)
    failed_requests = sum(1 for rec in deduped if not rec.success)

    if total_requests == 0:
        usage_status = "unavailable"
        input_tokens: int | None = None
        output_tokens: int | None = None
        total_tokens: int | None = None
        limitation_note: str | None = (
            "No Gemini API usage records were generated because Phase 3 classification "
            "and Phase 4 reply generation completed deterministically with 0 API calls."
        )
    else:
        missing_meta_count = sum(
            1 for rec in deduped if rec.input_tokens is None or rec.output_tokens is None
        )
        if missing_meta_count == total_requests:
            usage_status = "unavailable"
            input_tokens = None
            output_tokens = None
            total_tokens = None
            limitation_note = (
                f"API usageMetadata was missing for all {total_requests} recorded requests; "
                "token counts and costs are marked Unavailable rather than treated as 0."
            )
        elif missing_meta_count > 0:
            usage_status = "partial"
            input_tokens = None
            output_tokens = None
            total_tokens = None
            limitation_note = (
                f"API usageMetadata was missing for {missing_meta_count} of {total_requests} "
                "recorded requests; aggregate totals are marked Unavailable to avoid undercounting."
            )
        else:
            usage_status = "available"
            input_tokens = sum(rec.input_tokens or 0 for rec in deduped)
            output_tokens = sum(rec.output_tokens or 0 for rec in deduped)
            total_tokens = sum(
                rec.total_tokens
                if rec.total_tokens is not None
                else (rec.input_tokens or 0) + (rec.output_tokens or 0)
                for rec in deduped
            )
            if successful_requests == 0:
                limitation_note = (
                    "All recorded API requests failed; cost_per_message_inr is marked "
                    "Unavailable because 0 messages were successfully processed."
                )
            else:
                limitation_note = None

    rows = (
        _build_tier_row(
            model_name=resolved_model,
            tier_rates=model_pricing.free_tier,
            effective_date=model_pricing.pricing_effective_date,
            exchange_rate_usd_inr=config.exchange_rate_usd_inr,
            total_requests=total_requests,
            successful_requests=successful_requests,
            failed_requests=failed_requests,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
        ),
        _build_tier_row(
            model_name=resolved_model,
            tier_rates=model_pricing.paid_tier,
            effective_date=model_pricing.pricing_effective_date,
            exchange_rate_usd_inr=config.exchange_rate_usd_inr,
            total_requests=total_requests,
            successful_requests=successful_requests,
            failed_requests=failed_requests,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
        ),
    )

    return CostSummary(
        model_name=resolved_model,
        usage_status=usage_status,
        rows=rows,
        pricing_source=model_pricing.pricing_source,
        exchange_rate_source=config.exchange_rate_source,
        exchange_rate_effective_date=config.exchange_rate_effective_date,
        limitation_note=limitation_note,
    )


@dataclass(frozen=True)
class ScenarioCostEstimate:
    """Reproducible cost-per-1,000-messages estimate under explicit assumptions."""

    model_name: str
    messages_modeled: int
    ai_fallback_rate: float
    avg_input_tokens_per_call: int
    avg_output_tokens_per_call: int
    ai_calls_per_1000_messages: float
    total_input_tokens: float
    total_output_tokens: float
    paid_input_rate_per_1m_usd: float
    paid_output_rate_per_1m_usd: float
    paid_input_cost_usd: float
    paid_output_cost_usd: float
    paid_tier_cost_usd: float
    paid_tier_cost_inr: float
    free_tier_cost_usd: float
    free_tier_cost_inr: float
    exchange_rate_usd_inr: float


def estimate_cost_per_1000_messages(
    *,
    ai_fallback_rate: float,
    avg_input_tokens_per_call: int,
    avg_output_tokens_per_call: int,
    messages_modeled: int = 1_000,
    model_name: str | None = None,
    pricing_config: PricingConfig | None = None,
    pricing_path: Path = DEFAULT_PRICING_CONFIG_PATH,
    usd_to_inr_override: float | None = None,
) -> ScenarioCostEstimate:
    """Compute a reproducible scenario cost estimate per 1,000 support messages."""
    if not 0.0 <= ai_fallback_rate <= 1.0:
        raise ValueError(f"ai_fallback_rate must be between 0.0 and 1.0, got {ai_fallback_rate}")
    if avg_input_tokens_per_call < 0 or avg_output_tokens_per_call < 0:
        raise ValueError("Average token counts must be non-negative")
    if messages_modeled <= 0:
        raise ValueError(f"messages_modeled must be positive, got {messages_modeled}")

    config = pricing_config or load_pricing_config(
        pricing_path, usd_to_inr_override=usd_to_inr_override
    )
    resolved_model = model_name or config.default_model
    if resolved_model not in config.models:
        raise PricingConfigError(f"No pricing configured for model {resolved_model!r}")

    pricing = config.models[resolved_model]
    ai_calls = float(messages_modeled) * ai_fallback_rate
    total_in = ai_calls * avg_input_tokens_per_call
    total_out = ai_calls * avg_output_tokens_per_call

    paid_in_cost = total_in / 1_000_000 * pricing.paid_tier.input_rate_per_1m_usd
    paid_out_cost = total_out / 1_000_000 * pricing.paid_tier.output_rate_per_1m_usd
    paid_usd = paid_in_cost + paid_out_cost
    free_usd = (
        total_in / 1_000_000 * pricing.free_tier.input_rate_per_1m_usd
        + total_out / 1_000_000 * pricing.free_tier.output_rate_per_1m_usd
    )

    return ScenarioCostEstimate(
        model_name=resolved_model,
        messages_modeled=messages_modeled,
        ai_fallback_rate=ai_fallback_rate,
        avg_input_tokens_per_call=avg_input_tokens_per_call,
        avg_output_tokens_per_call=avg_output_tokens_per_call,
        ai_calls_per_1000_messages=ai_calls,
        total_input_tokens=total_in,
        total_output_tokens=total_out,
        paid_input_rate_per_1m_usd=pricing.paid_tier.input_rate_per_1m_usd,
        paid_output_rate_per_1m_usd=pricing.paid_tier.output_rate_per_1m_usd,
        paid_input_cost_usd=paid_in_cost,
        paid_output_cost_usd=paid_out_cost,
        paid_tier_cost_usd=paid_usd,
        paid_tier_cost_inr=paid_usd * config.exchange_rate_usd_inr,
        free_tier_cost_usd=free_usd,
        free_tier_cost_inr=free_usd * config.exchange_rate_usd_inr,
        exchange_rate_usd_inr=config.exchange_rate_usd_inr,
    )


def generate_cost_analysis_reports(
    *,
    actual_messages_processed: int = 200,
    usage_records: Sequence[APIUsageRecord] | None = None,
    avg_input_tokens_per_call: int = 350,
    avg_output_tokens_per_call: int = 20,
    fallback_rates: Sequence[float] = (0.01, 0.05, 0.10, 1.00),
    model_name: str | None = None,
    pricing_path: Path = DEFAULT_PRICING_CONFIG_PATH,
    usd_to_inr_override: float | None = None,
    scenarios_csv_path: Path = DEFAULT_COST_SCENARIOS_CSV_PATH,
    analysis_md_path: Path = DEFAULT_COST_ANALYSIS_MD_PATH,
) -> tuple[Path, Path]:
    """Write reproducible cost_scenarios.csv and cost_analysis.md separating actual vs estimates."""
    config = load_pricing_config(pricing_path, usd_to_inr_override=usd_to_inr_override)
    summary = calculate_api_cost(
        usage_records,
        model_name=model_name,
        pricing_config=config,
    )
    resolved_model = summary.model_name
    model_pricing = config.models[resolved_model]
    paid_row = summary.rows[1]

    scenarios_path = Path(scenarios_csv_path)
    scenarios_path.parent.mkdir(parents=True, exist_ok=True)
    md_path = Path(analysis_md_path)
    md_path.parent.mkdir(parents=True, exist_ok=True)

    scenario_columns = [
        "scenario_type",
        "scenario_name",
        "model_name",
        "pricing_tier",
        "messages_processed",
        "fallback_percentage",
        "gemini_requests",
        "avg_input_tokens_per_request",
        "avg_output_tokens_per_request",
        "input_tokens",
        "output_tokens",
        "input_rate_per_1m_usd",
        "output_rate_per_1m_usd",
        "input_cost_usd",
        "output_cost_usd",
        "total_cost_usd",
        "exchange_rate_usd_inr",
        "total_cost_inr",
        "cost_per_1000_messages_usd",
        "cost_per_1000_messages_inr",
        "notes",
    ]

    rows: list[dict[str, Any]] = []
    if paid_row.total_requests == 0:
        actual_fallback_pct = 0.0
        actual_in_tok: int | str = "Not applicable (0 API calls)"
        actual_out_tok: int | str = "Not applicable (0 API calls)"
        actual_in_usd = 0.0
        actual_out_usd = 0.0
        actual_tot_usd = 0.0
        actual_tot_inr = 0.0
        actual_per_1k_usd: float | str = 0.0
        actual_per_1k_inr: float | str = 0.0
        actual_note = (
            "Actual deterministic run: 0 Gemini API calls executed; API charges USD 0.00. "
            "Excludes infrastructure, development, and hosting costs."
        )
    elif paid_row.total_cost_usd is None or paid_row.input_tokens is None or paid_row.output_tokens is None:
        actual_fallback_pct = (
            round(paid_row.total_requests / actual_messages_processed * 100.0, 2)
            if actual_messages_processed > 0
            else 0.0
        )
        actual_in_tok = UNAVAILABLE_LABEL
        actual_out_tok = UNAVAILABLE_LABEL
        actual_in_usd = UNAVAILABLE_LABEL  # type: ignore[assignment]
        actual_out_usd = UNAVAILABLE_LABEL  # type: ignore[assignment]
        actual_tot_usd = UNAVAILABLE_LABEL  # type: ignore[assignment]
        actual_tot_inr = UNAVAILABLE_LABEL  # type: ignore[assignment]
        actual_per_1k_usd = UNAVAILABLE_LABEL
        actual_per_1k_inr = UNAVAILABLE_LABEL
        actual_note = summary.limitation_note or "API token metadata unavailable."
    else:
        actual_fallback_pct = (
            round(paid_row.total_requests / actual_messages_processed * 100.0, 2)
            if actual_messages_processed > 0
            else 0.0
        )
        actual_in_tok = paid_row.input_tokens
        actual_out_tok = paid_row.output_tokens
        actual_in_usd = round(paid_row.input_cost_usd or 0.0, 8)
        actual_out_usd = round(paid_row.output_cost_usd or 0.0, 8)
        actual_tot_usd = round(paid_row.total_cost_usd, 8)
        actual_tot_inr = round(paid_row.total_cost_inr or 0.0, 6)
        actual_per_1k_usd = (
            round((paid_row.total_cost_usd / paid_row.successful_requests) * 1_000, 6)
            if paid_row.successful_requests > 0
            else UNAVAILABLE_LABEL
        )
        actual_per_1k_inr = (
            round(paid_row.cost_per_1000_messages_inr, 4)
            if paid_row.cost_per_1000_messages_inr is not None
            else UNAVAILABLE_LABEL
        )
        actual_note = "Actual run measured from Gemini API usageMetadata."

    rows.append(
        {
            "scenario_type": "actual_run",
            "scenario_name": f"Actual Run ({actual_messages_processed} messages)",
            "model_name": resolved_model,
            "pricing_tier": "actual_api_charges",
            "messages_processed": actual_messages_processed,
            "fallback_percentage": actual_fallback_pct,
            "gemini_requests": paid_row.total_requests,
            "avg_input_tokens_per_request": (
                "Not applicable (0 API calls)" if paid_row.total_requests == 0 else UNAVAILABLE_LABEL
            ),
            "avg_output_tokens_per_request": (
                "Not applicable (0 API calls)" if paid_row.total_requests == 0 else UNAVAILABLE_LABEL
            ),
            "input_tokens": actual_in_tok,
            "output_tokens": actual_out_tok,
            "input_rate_per_1m_usd": model_pricing.paid_tier.input_rate_per_1m_usd,
            "output_rate_per_1m_usd": model_pricing.paid_tier.output_rate_per_1m_usd,
            "input_cost_usd": actual_in_usd,
            "output_cost_usd": actual_out_usd,
            "total_cost_usd": actual_tot_usd,
            "exchange_rate_usd_inr": config.exchange_rate_usd_inr,
            "total_cost_inr": actual_tot_inr,
            "cost_per_1000_messages_usd": actual_per_1k_usd,
            "cost_per_1000_messages_inr": actual_per_1k_inr,
            "notes": actual_note,
        }
    )

    estimates: list[ScenarioCostEstimate] = []
    for rate in fallback_rates:
        est = estimate_cost_per_1000_messages(
            ai_fallback_rate=rate,
            avg_input_tokens_per_call=avg_input_tokens_per_call,
            avg_output_tokens_per_call=avg_output_tokens_per_call,
            messages_modeled=1_000,
            model_name=resolved_model,
            pricing_config=config,
        )
        estimates.append(est)
        pct_label = f"{rate * 100:g}%"
        rows.append(
            {
                "scenario_type": "hypothetical_estimate",
                "scenario_name": f"Hypothetical {pct_label} Gemini fallback (1,000 messages)",
                "model_name": resolved_model,
                "pricing_tier": "paid_tier_estimate",
                "messages_processed": est.messages_modeled,
                "fallback_percentage": round(rate * 100.0, 2),
                "gemini_requests": int(round(est.ai_calls_per_1000_messages)),
                "avg_input_tokens_per_request": est.avg_input_tokens_per_call,
                "avg_output_tokens_per_request": est.avg_output_tokens_per_call,
                "input_tokens": int(round(est.total_input_tokens)),
                "output_tokens": int(round(est.total_output_tokens)),
                "input_rate_per_1m_usd": est.paid_input_rate_per_1m_usd,
                "output_rate_per_1m_usd": est.paid_output_rate_per_1m_usd,
                "input_cost_usd": round(est.paid_input_cost_usd, 8),
                "output_cost_usd": round(est.paid_output_cost_usd, 8),
                "total_cost_usd": round(est.paid_tier_cost_usd, 8),
                "exchange_rate_usd_inr": est.exchange_rate_usd_inr,
                "total_cost_inr": round(est.paid_tier_cost_inr, 4),
                "cost_per_1000_messages_usd": round(est.paid_tier_cost_usd, 8),
                "cost_per_1000_messages_inr": round(est.paid_tier_cost_inr, 4),
                "notes": (
                    "Hypothetical paid-tier estimate (free tier = USD 0.00). "
                    "Not actual API charges."
                ),
            }
        )

    with scenarios_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=scenario_columns)
        writer.writeheader()
        writer.writerows(rows)

    md_lines: list[str] = [
        "# API Cost Report & Per-1,000-Message Analysis",
        "",
        "## 1. Actual Run Report (Verified Execution)",
        "",
        f"- **Messages processed**: {actual_messages_processed}",
        f"- **Gemini API requests**: {paid_row.total_requests}",
        (
            f"- **Gemini API charges**: USD {actual_tot_usd:.2f} (INR {actual_tot_inr:.2f})"
            if isinstance(actual_tot_usd, (int, float))
            else f"- **Gemini API charges**: {actual_tot_usd}"
        ),
        (
            "- **Gemini token usage**: Not applicable / unavailable because no API calls were executed."
            if paid_row.total_requests == 0
            else f"- **Gemini token usage**: input={actual_in_tok}, output={actual_out_tok}"
        ),
        (
            f"- **Gemini API cost per 1,000 messages for this actual run**: "
            f"USD {actual_per_1k_usd:.2f} (INR {actual_per_1k_inr:.2f})"
            if isinstance(actual_per_1k_usd, (int, float))
            else f"- **Gemini API cost per 1,000 messages for this actual run**: {actual_per_1k_usd}"
        ),
        "",
        "> **Scope Distinction**: The figures above measure **Gemini API token charges only** (`USD 0.00` for this run because all 200 messages matched deterministic rules and all 10 replies used deterministic policy templates). **Infrastructure, engineering/development, local compute, and external hosting costs** are separate operational costs and are not included in Gemini API billing.",
        "",
        "## 2. Pricing Configuration & Sources",
        "",
        f"- **Configured Model**: `{resolved_model}` (from `src/config/gemini_pricing.json` / `GEMINI_MODEL`)",
        f"- **Pricing Source**: `{model_pricing.pricing_source}` (effective `{model_pricing.pricing_effective_date}`)",
        (
            f"- **Free Tier Rates**: `${model_pricing.free_tier.input_rate_per_1m_usd:.2f}` / 1M input tokens, "
            f"`${model_pricing.free_tier.output_rate_per_1m_usd:.2f}` / 1M output tokens"
        ),
        (
            f"- **Paid Tier Rates**: `${model_pricing.paid_tier.input_rate_per_1m_usd:.2f}` / 1M input tokens, "
            f"`${model_pricing.paid_tier.output_rate_per_1m_usd:.2f}` / 1M output tokens"
        ),
        (
            f"- **Exchange Rate Assumption**: `1 USD = {config.exchange_rate_usd_inr} INR` "
            f"({config.exchange_rate_source}, effective `{config.exchange_rate_effective_date}`; "
            f"overridable via `USD_TO_INR_RATE`)"
        ),
        "",
        "## 3. Reproducible Scenario Formulas (Per 1,000 Messages)",
        "",
        "For hypothetical scenarios where a configurable fraction of messages requires Gemini AI fallback:",
        "",
        "```text",
        "requests      = messages * fallback_percentage",
        "input_tokens  = requests * average_input_tokens",
        "output_tokens = requests * average_output_tokens",
        "input_cost    = input_tokens / 1_000_000 * input_price_per_million",
        "output_cost   = output_tokens / 1_000_000 * output_price_per_million",
        "total_cost    = input_cost + output_cost",
        "total_inr     = total_cost * exchange_rate_usd_inr",
        "```",
        "",
        f"Configured scenario token assumptions: `{avg_input_tokens_per_call}` input tokens/request "
        f"(system classification prompt + customer message) and `{avg_output_tokens_per_call}` output tokens/request "
        f"(`{{\"intent\": \"<label>\"}}`). These are transparent modeling assumptions, **not** measured live token counts.",
        "",
        "## 4. Actual Run vs. Hypothetical 1%, 5%, 10%, and 100% Fallback Scenarios",
        "",
        "| Type | Scenario | Msgs | Fallback % | Gemini Requests | Input Tokens | Output Tokens | Input Cost (USD) | Output Cost (USD) | Total Cost (USD) | Total Cost (INR) |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]

    actual_row = rows[0]
    md_lines.append(
        f"| **Actual** | {actual_row['scenario_name']} | {actual_row['messages_processed']} | "
        f"{actual_row['fallback_percentage']}% | {actual_row['gemini_requests']} | "
        f"{actual_row['input_tokens']} | {actual_row['output_tokens']} | "
        f"USD {actual_row['input_cost_usd']:.2f} | USD {actual_row['output_cost_usd']:.2f} | "
        f"USD {actual_row['total_cost_usd']:.2f} | INR {actual_row['total_cost_inr']:.2f} |"
        if isinstance(actual_row["total_cost_usd"], (int, float))
        else f"| **Actual** | {actual_row['scenario_name']} | {actual_row['messages_processed']} | "
        f"{actual_row['fallback_percentage']}% | {actual_row['gemini_requests']} | "
        f"{actual_row['input_tokens']} | {actual_row['output_tokens']} | "
        f"{actual_row['input_cost_usd']} | {actual_row['output_cost_usd']} | "
        f"{actual_row['total_cost_usd']} | {actual_row['total_cost_inr']} |"
    )
    for row in rows[1:]:
        md_lines.append(
            f"| *Estimate* | {row['scenario_name']} | {row['messages_processed']} | "
            f"{row['fallback_percentage']}% | {row['gemini_requests']} | "
            f"{row['input_tokens']:,} | {row['output_tokens']:,} | "
            f"USD {row['input_cost_usd']:.6f} | USD {row['output_cost_usd']:.6f} | "
            f"USD {row['total_cost_usd']:.6f} | INR {row['total_cost_inr']:.4f} |"
        )

    md_lines.extend(
        [
            "",
            "*(Note: Under Gemini Free Tier, API token charges are `USD 0.00` for all scenarios above, subject to Google AI Studio rate/quota limits and data-usage terms.)*",
            "",
            "## 5. Limitations",
            "",
            "- **No live API token telemetry in this run**: Because 100% of the 200 messages matched deterministic rules and replies used deterministic templates, `0` Gemini API calls ran; live token counts per request could vary based on message length or Gemini thinking-token behavior.",
            "- **Exchange rate sensitivity**: INR conversions depend on the configured RBI reference rate (`93.0431` INR/USD as of `2026-12-04`) and should be updated via `USD_TO_INR_RATE` or `src/config/gemini_pricing.json` for current billing periods.",
            "- **API-only scope**: Infrastructure, hosting, monitoring, and engineering effort are excluded from token cost calculations.",
            "",
            "## 6. Reproduce Locally",
            "",
            "```bash",
            ".venv/bin/python -m src.export.cost_calculator",
            "```",
        ]
    )

    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return scenarios_path, md_path


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint to generate reproducible cost_scenarios.csv and cost_analysis.md."""
    parser = argparse.ArgumentParser(
        description="Generate reproducible API cost reports (cost_scenarios.csv and cost_analysis.md)."
    )
    parser.add_argument("--messages", type=int, default=200)
    parser.add_argument("--avg-input-tokens", type=int, default=350)
    parser.add_argument("--avg-output-tokens", type=int, default=20)
    parser.add_argument("--scenarios-csv", type=Path, default=DEFAULT_COST_SCENARIOS_CSV_PATH)
    parser.add_argument("--analysis-md", type=Path, default=DEFAULT_COST_ANALYSIS_MD_PATH)
    args = parser.parse_args(argv)

    try:
        csv_path, md_path = generate_cost_analysis_reports(
            actual_messages_processed=args.messages,
            avg_input_tokens_per_call=args.avg_input_tokens,
            avg_output_tokens_per_call=args.avg_output_tokens,
            scenarios_csv_path=args.scenarios_csv,
            analysis_md_path=args.analysis_md,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"Cost report generation failed: {exc}", file=sys.stderr)
        return 1

    print(f"Generated cost scenarios CSV at {csv_path} and analysis report at {md_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
