"""Gemini AI fallback classifier with strict intent validation and error handling."""

from __future__ import annotations

import json
import logging
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

from src.config.settings import (
    ALLOWED_INTENTS,
    ALLOWED_INTENTS_SET,
    DEFAULT_GEMINI_MODEL,
    DEFAULT_PROMPT_PATH,
    Settings,
)

logger = logging.getLogger(__name__)

_DEFAULT_SYSTEM_PROMPT = (
    "Classify the customer support message into exactly one of these intents: "
    + ", ".join(ALLOWED_INTENTS)
    + '. Respond ONLY with JSON: {"intent": "<label>"}.'
)


class AIClassificationError(Exception):
    """Base exception for AI classification failures."""


class GeminiUnavailableError(AIClassificationError):
    """Raised when Gemini AI fallback is disabled or missing an API key."""


class GeminiAPIError(AIClassificationError):
    """Raised when the Gemini API call fails due to network, HTTP, or response errors."""


class InvalidIntentLabelError(AIClassificationError):
    """Raised when a model returns an unknown, empty, or malformed intent label."""


_SECRET_AND_PII_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"AIza[0-9A-Za-z\-_]{8,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"([?&](?:api_key|key)=)[^&\s]+", re.IGNORECASE), r"\1[REDACTED]"),
    (
        re.compile(r"(x-goog-api-key[\"'\s:=]+)[^\s,\"'}]+", re.IGNORECASE),
        r"\1[REDACTED]",
    ),
    (
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        "[REDACTED_EMAIL]",
    ),
    (re.compile(r"\b(?:\+?91[\s-]?)?[6-9]\d{9}\b"), "[REDACTED_PHONE]"),
)


def sanitize_sensitive_text(text: str) -> str:
    """Redact API keys and common customer contact PII before logging or persisting errors."""
    cleaned = text
    for pattern, replacement in _SECRET_AND_PII_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned


def validate_intent(label: str) -> str:
    """Strictly validate that a candidate label belongs to the 8 approved intents."""
    if not isinstance(label, str):
        raise InvalidIntentLabelError(f"Intent label must be a string, got {type(label).__name__}")

    cleaned = label.strip()
    if cleaned in ALLOWED_INTENTS_SET:
        return cleaned

    safe_label = sanitize_sensitive_text(cleaned)
    if len(safe_label) > 80:
        safe_label = safe_label[:77] + "..."
    raise InvalidIntentLabelError(
        f"Invalid intent label {safe_label!r}; allowed intents are {ALLOWED_INTENTS}"
    )


def parse_gemini_intent_response(response_text: str) -> str:
    """Parse and strictly validate the intent label from Gemini's response text."""
    raw = response_text.strip()
    if not raw:
        raise InvalidIntentLabelError("Gemini returned an empty response")

    # Strip optional markdown code fences if a model wraps JSON in ```json ... ```
    if raw.startswith("```"):
        lines = raw.splitlines()
        if len(lines) >= 3 and lines[-1].strip() == "```":
            raw = "\n".join(lines[1:-1]).strip()

    if raw.startswith("{"):
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise InvalidIntentLabelError(f"Gemini returned invalid JSON: {exc}") from exc
        if not isinstance(payload, dict) or "intent" not in payload:
            raise InvalidIntentLabelError("Gemini JSON response is missing required 'intent' key")
        return validate_intent(str(payload["intent"]))

    return validate_intent(raw)


def _extract_candidate_text(api_payload: dict[str, Any]) -> str:
    """Extract the generated text from a Gemini generateContent JSON payload."""
    candidates = api_payload.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise GeminiAPIError("Gemini API response contained no candidates")

    first = candidates[0]
    if not isinstance(first, dict):
        raise GeminiAPIError("Gemini API response candidate has unexpected structure")

    content = first.get("content")
    if not isinstance(content, dict):
        raise GeminiAPIError("Gemini API response candidate missing content")

    parts = content.get("parts")
    if not isinstance(parts, list) or not parts:
        raise GeminiAPIError("Gemini API response candidate missing parts")

    text_chunks = [part.get("text", "") for part in parts if isinstance(part, dict)]
    combined = "".join(text_chunks).strip()
    if not combined:
        raise GeminiAPIError("Gemini API response candidate contained empty text")
    return combined


TransportCallable = Callable[[str, dict[str, Any], dict[str, str], float], dict[str, Any]]


def _default_urllib_transport(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    timeout_seconds: float,
) -> dict[str, Any]:
    """Send an HTTP POST JSON request using Python stdlib urllib without exposing secrets."""
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url=url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            raw_body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        raise GeminiAPIError(
            sanitize_sensitive_text(f"Gemini API HTTP error {exc.code}: {exc.reason}")
        ) from exc
    except urllib.error.URLError as exc:
        raise GeminiAPIError(
            sanitize_sensitive_text(f"Gemini API connection error: {exc.reason}")
        ) from exc
    except TimeoutError as exc:
        raise GeminiAPIError(
            f"Gemini API request timed out after {timeout_seconds}s"
        ) from exc

    try:
        decoded = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise GeminiAPIError(f"Gemini API returned non-JSON body: {exc}") from exc

    if not isinstance(decoded, dict):
        raise GeminiAPIError("Gemini API returned unexpected non-object JSON payload")
    return decoded


class GeminiClassifier:
    """Optional Gemini AI fallback classifier for genuinely ambiguous messages."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str = DEFAULT_GEMINI_MODEL,
        prompt_path: Path = DEFAULT_PROMPT_PATH,
        timeout_seconds: float = 15.0,
        enabled: bool = True,
        transport: TransportCallable | None = None,
    ) -> None:
        self._api_key = api_key.strip() if api_key else None
        self.model = model.strip() or DEFAULT_GEMINI_MODEL
        self.prompt_path = Path(prompt_path)
        self.timeout_seconds = timeout_seconds
        self.enabled = enabled
        self._transport = transport or _default_urllib_transport
        self._system_prompt = self._load_prompt()

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        transport: TransportCallable | None = None,
    ) -> GeminiClassifier:
        """Create a GeminiClassifier configured from application Settings."""
        return cls(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            prompt_path=settings.classification_prompt_path,
            timeout_seconds=settings.gemini_timeout_seconds,
            enabled=settings.enable_ai_fallback,
            transport=transport,
        )

    @property
    def is_available(self) -> bool:
        """Return True when AI fallback is enabled and an API key is present."""
        return self.enabled and bool(self._api_key)

    def _load_prompt(self) -> str:
        if self.prompt_path.is_file():
            content = self.prompt_path.read_text(encoding="utf-8").strip()
            if content:
                return content
        return _DEFAULT_SYSTEM_PROMPT

    def classify(self, message: str) -> str:
        """Classify a single ambiguous message via Gemini and return a validated intent.

        Raises:
            ValueError: If message text is empty.
            GeminiUnavailableError: If AI fallback is disabled or API key is missing.
            GeminiAPIError: If the Gemini API call fails or returns malformed data.
            InvalidIntentLabelError: If Gemini returns a label outside ALLOWED_INTENTS.
        """
        if not message or not message.strip():
            raise ValueError("Cannot classify empty message")
        if not self.enabled:
            raise GeminiUnavailableError("Gemini AI fallback is disabled")
        if not self._api_key:
            raise GeminiUnavailableError("GEMINI_API_KEY is not configured")

        endpoint = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent"
        )
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self._api_key,
        }
        payload: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": self._system_prompt}]},
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": f"Customer message:\n{message}"}],
                }
            ],
            "generationConfig": {
                "temperature": 0.0,
                "maxOutputTokens": 128,
                "responseMimeType": "application/json",
            },
        }

        logger.debug("Calling Gemini model %s for ambiguous message classification", self.model)
        response_payload = self._transport(endpoint, payload, headers, self.timeout_seconds)
        response_text = _extract_candidate_text(response_payload)
        return parse_gemini_intent_response(response_text)
