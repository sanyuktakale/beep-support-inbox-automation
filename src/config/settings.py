"""Environment-based configuration and shared constants for classification."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

ALLOWED_INTENTS: tuple[str, ...] = (
    "payment_failed",
    "refund_request",
    "certificate_not_received",
    "login_issue",
    "course_access",
    "price_question",
    "job_guarantee_question",
    "stop_messages",
)

ALLOWED_INTENTS_SET: frozenset[str] = frozenset(ALLOWED_INTENTS)

PROJECT_ROOT: Path = Path(__file__).resolve().parents[2]
DEFAULT_INPUT_CSV: Path = PROJECT_ROOT / "data" / "input" / "support_messages_200.csv"
DEFAULT_OUTPUT_CSV: Path = PROJECT_ROOT / "data" / "output" / "classifications.csv"
DEFAULT_PROMPT_PATH: Path = PROJECT_ROOT / "prompts" / "classification_prompt.txt"
DEFAULT_ENV_PATH: Path = PROJECT_ROOT / ".env"
DEFAULT_GEMINI_MODEL: str = "gemini-3.5-flash-lite"
EXPECTED_RECORD_COUNT: int = 200


def load_dotenv(env_path: Path = DEFAULT_ENV_PATH) -> None:
    """Load key=value pairs from a .env file without overriding existing env vars."""
    if not env_path.is_file():
        return

    with env_path.open("r", encoding="utf-8") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            if key.startswith("export "):
                key = key[len("export ") :].strip()
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
                value = value[1:-1]
            if key and key not in os.environ:
                os.environ[key] = value


def _parse_bool(value: str | None, default: bool) -> bool:
    if value is None or not value.strip():
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return default


def _parse_float(value: str | None, default: float) -> float:
    if value is None or not value.strip():
        return default
    try:
        parsed = float(value.strip())
        return parsed if parsed > 0 else default
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    """Application settings loaded from environment variables."""

    input_csv_path: Path = DEFAULT_INPUT_CSV
    output_csv_path: Path = DEFAULT_OUTPUT_CSV
    classification_prompt_path: Path = DEFAULT_PROMPT_PATH
    gemini_api_key: str | None = field(default=None, repr=False)
    gemini_model: str = DEFAULT_GEMINI_MODEL
    gemini_timeout_seconds: float = 15.0
    enable_ai_fallback: bool = True
    expected_record_count: int = EXPECTED_RECORD_COUNT
    log_level: str = "INFO"

    @property
    def has_gemini_api_key(self) -> bool:
        """Return True when a non-empty Gemini API key is configured."""
        return bool(self.gemini_api_key and self.gemini_api_key.strip())


def get_settings(
    *,
    env_path: Path | None = DEFAULT_ENV_PATH,
    input_csv_path: Path | None = None,
    output_csv_path: Path | None = None,
    enable_ai_fallback: bool | None = None,
    expected_record_count: int | None = None,
) -> Settings:
    """Build Settings from optional .env file, environment variables, and overrides."""
    if env_path is not None:
        load_dotenv(env_path)

    raw_api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    api_key = raw_api_key or None

    raw_model = os.environ.get("GEMINI_MODEL", "").strip()
    model = raw_model or DEFAULT_GEMINI_MODEL

    env_enable_ai = _parse_bool(os.environ.get("ENABLE_AI_FALLBACK"), default=True)
    resolved_enable_ai = env_enable_ai if enable_ai_fallback is None else enable_ai_fallback

    timeout = _parse_float(os.environ.get("GEMINI_TIMEOUT_SECONDS"), default=15.0)
    log_level = os.environ.get("LOG_LEVEL", "INFO").strip().upper() or "INFO"

    return Settings(
        input_csv_path=input_csv_path or Path(os.environ.get("INPUT_CSV_PATH", DEFAULT_INPUT_CSV)),
        output_csv_path=output_csv_path or Path(os.environ.get("OUTPUT_CSV_PATH", DEFAULT_OUTPUT_CSV)),
        classification_prompt_path=Path(
            os.environ.get("CLASSIFICATION_PROMPT_PATH", DEFAULT_PROMPT_PATH)
        ),
        gemini_api_key=api_key,
        gemini_model=model,
        gemini_timeout_seconds=timeout,
        enable_ai_fallback=resolved_enable_ai,
        expected_record_count=(
            EXPECTED_RECORD_COUNT if expected_record_count is None else expected_record_count
        ),
        log_level=log_level,
    )


def configure_logging(level: str = "INFO") -> None:
    """Configure root logging cleanly without exposing sensitive configuration."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(
        level=numeric_level,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
