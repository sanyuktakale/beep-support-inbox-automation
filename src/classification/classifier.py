"""Hybrid support message classifier combining deterministic rules, evidence, and Gemini fallback."""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from src.classification.ai_classifier import (
    GeminiAPIError,
    GeminiClassifier,
    GeminiUnavailableError,
    InvalidIntentLabelError,
    sanitize_sensitive_text,
    validate_intent,
)
from src.classification.evidence import IntentEvidence, extract_intent_evidence
from src.classification.rules import classify_with_rules
from src.config.settings import ALLOWED_INTENTS
from src.processing.csv_reader import SupportMessage

logger = logging.getLogger(__name__)

RULES_CONFIDENCE_THRESHOLD: float = 0.75


@dataclass(frozen=True)
class ClassificationResult:
    """Backward-compatible classification result for a single support message."""

    message_id: str
    intent: str
    source: str  # "rules" | "gemini" | "fallback"
    status: str  # "classified" | "gemini_unavailable" | "gemini_error" | "invalid_ai_label"
    matched_rule: str | None = None
    error: str | None = None
    needs_human_review: bool = False
    confidence: float = 0.0
    matched_rules: tuple[str, ...] = ()
    evidence: tuple[str, ...] = ()
    reason: str = ""
    confidence_type: str = "rule_calibrated"


@dataclass(frozen=True)
class ClassificationDecision:
    """Rich classification decision with calibrated confidence, evidence, and human-review flag."""

    intent: str
    confidence: float
    matched_rules: tuple[str, ...]
    evidence: tuple[str, ...]
    source: str
    needs_human_review: bool
    reason: str
    status: str = "classified"
    error: str | None = None
    confidence_type: str = "rule_calibrated"

    def to_result(self, message_id: str = "") -> ClassificationResult:
        """Convert this structured decision into a backward-compatible ClassificationResult."""
        return ClassificationResult(
            message_id=message_id,
            intent=self.intent,
            source=self.source,
            status=self.status,
            matched_rule=self.matched_rules[0] if self.matched_rules else None,
            error=self.error,
            needs_human_review=self.needs_human_review,
            confidence=self.confidence,
            matched_rules=self.matched_rules,
            evidence=self.evidence,
            reason=self.reason,
            confidence_type=self.confidence_type,
        )


def _select_provisional_intent(evidence: IntentEvidence) -> tuple[str, float, str, str]:
    """Select an approved provisional intent from extracted evidence without unconditional defaults."""
    scores = evidence.provisional_scores
    best_score = max(scores.values()) if scores else 0.0

    if best_score > 0.0:
        # Preserve deterministic tie-breaking order across ALLOWED_INTENTS while disclosing ties.
        tied_intents = [intent for intent in ALLOWED_INTENTS if scores[intent] == best_score]
        competing_intents = [intent for intent in ALLOWED_INTENTS if scores[intent] > 0.0]
        best_intent = tied_intents[0]

        if len(tied_intents) > 1:
            calibrated_conf = round(min(0.45, 0.25 + best_score * 0.25), 2)
            confidence_type = "calibrated_tie"
            reason = (
                f"Low-confidence provisional intent {best_intent!r} tied across competing intents "
                f"{tied_intents} (score={best_score:.2f}); human review required"
            )
        else:
            calibrated_conf = round(min(0.65, 0.35 + best_score * 0.35), 2)
            confidence_type = "calibrated_evidence"
            competing_note = (
                f" (competing signals: {competing_intents})"
                if len(competing_intents) > 1
                else ""
            )
            reason = (
                f"Low-confidence provisional intent {best_intent!r} from partial clues "
                f"(score={best_score:.2f}){competing_note}; human review recommended"
            )
        return validate_intent(best_intent), calibrated_conf, confidence_type, reason

    # Zero domain clues matched: choose non-unconditional provisional label by structural cue.
    provisional = "price_question" if "?" in evidence.normalized_text else "login_issue"
    return (
        validate_intent(provisional),
        0.15,
        "uncalibrated_structural_cue",
        (
            f"No intent-specific clues found; uncalibrated provisional label {provisional!r} "
            f"(structural cue) requires human review"
        ),
    )


class HybridClassifier:
    """Classifies messages with deterministic rules first and Gemini AI fallback second."""

    def __init__(
        self,
        ai_classifier: GeminiClassifier | None = None,
        *,
        raise_on_ai_error: bool = False,
        min_rule_confidence: float = RULES_CONFIDENCE_THRESHOLD,
    ) -> None:
        self.ai_classifier = ai_classifier
        self.raise_on_ai_error = raise_on_ai_error
        self.min_rule_confidence = min_rule_confidence

    def classify_decision(
        self, message: str, message_id: str = ""
    ) -> ClassificationDecision:
        """Return a structured ClassificationDecision with confidence, evidence, and review flag."""
        if not isinstance(message, str) or not message.strip():
            raise ValueError("Cannot classify empty message text")

        rule_match = classify_with_rules(message)
        if rule_match is not None and rule_match.confidence >= self.min_rule_confidence:
            intent = validate_intent(rule_match.intent)
            evidence_items = (
                rule_match.evidence.summary_items() if rule_match.evidence is not None else ()
            )
            matched = rule_match.matched_rules or (rule_match.rule_name,)
            return ClassificationDecision(
                intent=intent,
                confidence=round(rule_match.confidence, 2),
                matched_rules=matched,
                evidence=evidence_items,
                source="rules",
                needs_human_review=False,
                reason=f"Matched deterministic rule {rule_match.rule_name!r}",
                status="classified",
                confidence_type="rule_calibrated",
            )

        extracted_evidence = (
            rule_match.evidence
            if rule_match is not None and rule_match.evidence is not None
            else extract_intent_evidence(message)
        )
        evidence_items = extracted_evidence.summary_items()

        logger.info(
            "Message %s had insufficient rule confidence; routing to Gemini fallback",
            message_id or "<inline>",
        )

        provisional_intent, provisional_conf, provisional_conf_type, provisional_reason = (
            _select_provisional_intent(extracted_evidence)
        )

        if self.ai_classifier is None or not self.ai_classifier.is_available:
            unavailable_reason = "Gemini fallback is unavailable (missing GEMINI_API_KEY or disabled)"
            logger.warning("Message %s: %s", message_id or "<inline>", unavailable_reason)
            if self.raise_on_ai_error:
                raise GeminiUnavailableError(unavailable_reason)
            return ClassificationDecision(
                intent=provisional_intent,
                confidence=provisional_conf,
                matched_rules=(),
                evidence=evidence_items,
                source="fallback",
                needs_human_review=True,
                reason=f"{unavailable_reason}; {provisional_reason}",
                status="gemini_unavailable",
                error=unavailable_reason,
                confidence_type=provisional_conf_type,
            )

        try:
            ai_intent = validate_intent(self.ai_classifier.classify(message))
            return ClassificationDecision(
                intent=ai_intent,
                confidence=0.85,
                matched_rules=("gemini_fallback",),
                evidence=evidence_items,
                source="gemini",
                needs_human_review=False,
                reason="Classified by Gemini AI fallback and validated against approved intents",
                status="classified",
                confidence_type="ai_fallback",
            )
        except GeminiUnavailableError as exc:
            safe_err = sanitize_sensitive_text(str(exc))
            logger.warning("Message %s Gemini unavailable: %s", message_id or "<inline>", safe_err)
            if self.raise_on_ai_error:
                raise
            return ClassificationDecision(
                intent=provisional_intent,
                confidence=provisional_conf,
                matched_rules=(),
                evidence=evidence_items,
                source="fallback",
                needs_human_review=True,
                reason=f"Gemini unavailable ({safe_err}); {provisional_reason}",
                status="gemini_unavailable",
                error=safe_err,
                confidence_type=provisional_conf_type,
            )
        except InvalidIntentLabelError as exc:
            safe_err = sanitize_sensitive_text(str(exc))
            logger.error("Message %s invalid AI label rejected: %s", message_id or "<inline>", safe_err)
            if self.raise_on_ai_error:
                raise
            return ClassificationDecision(
                intent=provisional_intent,
                confidence=provisional_conf,
                matched_rules=(),
                evidence=evidence_items,
                source="fallback",
                needs_human_review=True,
                reason=f"Invalid AI label rejected ({safe_err}); {provisional_reason}",
                status="invalid_ai_label",
                error=safe_err,
                confidence_type=provisional_conf_type,
            )
        except GeminiAPIError as exc:
            safe_err = sanitize_sensitive_text(str(exc))
            logger.error("Message %s Gemini API error: %s", message_id or "<inline>", safe_err)
            if self.raise_on_ai_error:
                raise
            return ClassificationDecision(
                intent=provisional_intent,
                confidence=provisional_conf,
                matched_rules=(),
                evidence=evidence_items,
                source="fallback",
                needs_human_review=True,
                reason=f"Gemini API error ({safe_err}); {provisional_reason}",
                status="gemini_error",
                error=safe_err,
                confidence_type=provisional_conf_type,
            )

    def classify_message(self, message: str, message_id: str = "") -> ClassificationResult:
        """Classify a single message and return a backward-compatible ClassificationResult."""
        return self.classify_decision(message, message_id=message_id).to_result(
            message_id=message_id
        )

    def classify_batch(self, messages: Sequence[SupportMessage]) -> list[ClassificationResult]:
        """Classify an ordered sequence of SupportMessage objects, preserving order."""
        results: list[ClassificationResult] = []
        for item in messages:
            results.append(self.classify_message(item.message, message_id=item.message_id))

        source_counts = Counter(result.source for result in results)
        status_counts = Counter(result.status for result in results)
        logger.info(
            "Batch classification complete: total=%d sources=%s statuses=%s",
            len(results),
            dict(source_counts),
            dict(status_counts),
        )
        return results
