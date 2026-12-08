"""Phase 5 export engine and API cost calculator package."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.export.cost_calculator import (
    APIUsageRecord,
    CostReportRow,
    CostSummary,
    PricingConfig,
    ScenarioCostEstimate,
    calculate_api_cost,
    estimate_cost_per_1000_messages,
    generate_cost_analysis_reports,
    load_pricing_config,
)

if TYPE_CHECKING:
    from src.export.exporter import (
        BeepSubmissionResult,
        ExportPaths,
        ExportResult,
        export_beep_submission_csv,
        run_export_pipeline,
    )

__all__ = [
    "APIUsageRecord",
    "BeepSubmissionResult",
    "CostReportRow",
    "CostSummary",
    "ExportPaths",
    "ExportResult",
    "PricingConfig",
    "ScenarioCostEstimate",
    "calculate_api_cost",
    "estimate_cost_per_1000_messages",
    "export_beep_submission_csv",
    "generate_cost_analysis_reports",
    "load_pricing_config",
    "run_export_pipeline",
]


def __getattr__(name: str) -> Any:
    if name in {
        "BeepSubmissionResult",
        "ExportPaths",
        "ExportResult",
        "export_beep_submission_csv",
        "run_export_pipeline",
    }:
        from src.export import exporter

        return getattr(exporter, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
