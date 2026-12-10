from datetime import datetime, timezone
import math
import uuid
from typing import Any, Dict, Optional
from app.core.config import settings


class ContentModerationEngine:
    """
    Module 6: Policy-based Content Moderation Decision Engine.

    Maintains strict separation between:
    1. AI Prediction (label)
    2. Confidence score
    3. Automated Recommendation (Publish, Manual Review, Block)
    4. Final Status (APPROVED, FLAGGED_FOR_REVIEW, BLOCKED)
    5. Decision Source (AUTOMATIC vs HUMAN_REQUIRED) and Human / Admin Decision
    """

    NOTICE_UNSUPPORTED_LANG = "Language support is limited for this input. Manual review may be required."
    VALID_AUTO_LABELS = ("Normal", "Offensive", "Hate Speech")

    @staticmethod
    def _parse_valid_confidence(prediction: Dict[str, Any]) -> Optional[float]:
        """Return finite float confidence in [0.0, 1.0], or None if unavailable/invalid."""
        if "confidence_available" in prediction and prediction.get("confidence_available") is not True:
            return None
        raw = prediction.get("confidence")
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            return None
        conf = float(raw)
        if not math.isfinite(conf) or conf < 0.0 or conf > 1.0:
            return None
        return conf

    @classmethod
    def _has_conflicting_signals(cls, label: str, prediction: Dict[str, Any]) -> Optional[str]:
        """Detect internal inconsistencies between predicted label and probabilities or raw toxicity scores.
        Note: multi-label toxicity heads are not mutually exclusive softmax probabilities, so
        Offensive (toxicity) >= Hate Speech (identity_attack) is expected for Hate Speech.
        """
        probs = prediction.get("probabilities")
        if isinstance(probs, dict) and probs:
            label_prob = probs.get(label)
            normal_prob = probs.get("Normal")
            if isinstance(label_prob, (int, float)) and not isinstance(label_prob, bool) and math.isfinite(label_prob):
                if label == "Normal":
                    for harmful_lbl in ("Offensive", "Hate Speech"):
                        other_prob = probs.get(harmful_lbl)
                        if (
                            isinstance(other_prob, (int, float))
                            and not isinstance(other_prob, bool)
                            and math.isfinite(other_prob)
                            and float(other_prob) >= float(label_prob)
                        ):
                            return (
                                "Automated prediction signals were internally inconsistent, "
                                "so your submission has been routed for human moderation review."
                            )
                elif label in ("Offensive", "Hate Speech"):
                    if (
                        isinstance(normal_prob, (int, float))
                        and not isinstance(normal_prob, bool)
                        and math.isfinite(normal_prob)
                        and (float(normal_prob) >= float(label_prob) or float(normal_prob) >= 0.5)
                    ):
                        return (
                            "Automated prediction signals were internally inconsistent, "
                            "so your submission has been routed for human moderation review."
                        )

        raw_scores = prediction.get("raw_toxicity_scores")
        if isinstance(raw_scores, dict) and label == "Normal":
            tox = raw_scores.get("toxicity")
            ia = raw_scores.get("identity_attack")
            if (
                (isinstance(tox, (int, float)) and not isinstance(tox, bool) and math.isfinite(tox) and float(tox) >= settings.UNCERTAIN_TOXICITY_THRESHOLD)
                or (isinstance(ia, (int, float)) and not isinstance(ia, bool) and math.isfinite(ia) and float(ia) >= settings.IDENTITY_ATTACK_THRESHOLD_UNCERTAIN)
            ):
                return (
                    "Automated toxicity indicators were ambiguous for this content, "
                    "so your submission has been routed for human moderation review."
                )
        return None

    @classmethod
    def _human_review_result(cls, user_explanation: str) -> Dict[str, Any]:
        return {
            "recommendation": "Manual Review",
            "final_status": "FLAGGED_FOR_REVIEW",
            "decision_source": "HUMAN_REQUIRED",
            "rejection_reason": None,
            "automated_decision": None,
            "user_explanation": user_explanation,
        }

    @classmethod
    def _automated_result(
        cls,
        *,
        recommendation: str,
        final_status: str,
        label: str,
        confidence: float,
        user_explanation: str,
        rejection_reason: Optional[str] = None,
    ) -> Dict[str, Any]:
        now_iso = datetime.now(timezone.utc).isoformat()
        return {
            "recommendation": recommendation,
            "final_status": final_status,
            "decision_source": "AUTOMATIC",
            "rejection_reason": rejection_reason,
            "automated_decision": {
                "decision_id": str(uuid.uuid4()),
                "decision": final_status,
                "decision_source": "AUTOMATIC",
                "predicted_class": label,
                "confidence": round(confidence, 4),
                "reason": rejection_reason or user_explanation,
                "decided_at": now_iso,
            },
            "user_explanation": user_explanation,
        }

    @classmethod
    def process_moderation(cls, prediction: Dict[str, Any], lang_info: Dict[str, Any] = None) -> Dict[str, Any]:
        """
        Processes AI prediction and determines transparent moderation workflow results.
        Never auto-publishes or auto-blocks unless ENABLE_AUTO_MODERATION is True,
        English language is supported, model inference succeeded without fallback or truncation,
        confidence is finite and high enough for that class threshold, and signals agree.
        """
        label = prediction.get("predicted_class", prediction.get("label", "Uncertain"))
        is_low_conf = bool(prediction.get("is_low_confidence", False))
        was_truncated = bool(prediction.get("was_truncated", False))
        prediction_source = prediction.get("prediction_source")
        is_fallback = bool(
            prediction.get("is_fallback")
            or prediction.get("model_name") == "heuristic-fallback"
            or prediction_source in {"heuristic_fallback", "unsupported_language"}
        )

        # 1. Language Support Check: unsupported / non-English / Hinglish / mixed scripts ALWAYS require human review
        if lang_info and not lang_info.get("is_supported", False):
            return cls._human_review_result(
                "Your submission is pending human moderation review because the detected language is not supported for automatic moderation."
            )

        # 2. Fallback / Unavailable Model Check: never auto-moderate on heuristic keywords
        if is_fallback:
            if label in {"Hate Speech", "Offensive"}:
                return cls._human_review_result(
                    "Your submission matched heuristic safety indicators while the automated model is unavailable and is pending human review."
                )
            return cls._human_review_result(
                "Automated moderation is in uncertain fallback mode, so your submission is pending human review before publishing."
            )

        # 3. Confidence Availability, Truncation & Label Integrity Check
        confidence = cls._parse_valid_confidence(prediction)
        if (
            confidence is None
            or label not in cls.VALID_AUTO_LABELS
            or is_low_conf
            or was_truncated
            or prediction.get("uncertainty_reason")
            or confidence < settings.CONFIDENCE_THRESHOLD_LOW
        ):
            return cls._human_review_result(
                prediction.get("uncertainty_reason")
                or "Your submission is pending review by our human moderation team because automated confidence was too low or incomplete."
            )

        # 4. Internal Signal Consistency Check
        conflict_reason = cls._has_conflicting_signals(label, prediction)
        if conflict_reason:
            return cls._human_review_result(conflict_reason)

        # 5. Global Configurable Safety Switch
        if not settings.ENABLE_AUTO_MODERATION:
            return cls._human_review_result(
                "Automated moderation decisions are provisional until evaluation is complete; your submission is pending human review."
            )

        # 6. Evaluation-Backed High-Confidence Automatic Decision Thresholds
        hate_threshold = max(settings.CONFIDENCE_THRESHOLD_HIGH, settings.AUTO_BLOCK_HATE_THRESHOLD)
        offensive_threshold = max(settings.CONFIDENCE_THRESHOLD_HIGH, settings.AUTO_BLOCK_OFFENSIVE_THRESHOLD)
        normal_threshold = max(settings.CONFIDENCE_THRESHOLD_HIGH, settings.AUTO_APPROVE_NORMAL_THRESHOLD)

        if label == "Hate Speech":
            if confidence >= hate_threshold:
                reason = (
                    f"Automatically blocked by OpenVibe AI moderation for high-confidence hate speech "
                    f"({confidence:.1%} model confidence). You may submit an appeal for human review if you believe this decision is incorrect."
                )
                return cls._automated_result(
                    recommendation="Block",
                    final_status="BLOCKED",
                    label=label,
                    confidence=confidence,
                    user_explanation=reason,
                    rejection_reason=reason,
                )
            return cls._human_review_result(
                "Your submission requires human moderation review before a final decision can be made."
            )

        if label == "Offensive":
            if confidence >= offensive_threshold:
                reason = (
                    f"Automatically blocked by OpenVibe AI moderation for high-confidence offensive language "
                    f"({confidence:.1%} model confidence). You may submit an appeal for human review if you believe this decision is incorrect."
                )
                return cls._automated_result(
                    recommendation="Block",
                    final_status="BLOCKED",
                    label=label,
                    confidence=confidence,
                    user_explanation=reason,
                    rejection_reason=reason,
                )
            return cls._human_review_result(
                "Your submission requires human moderation review before a final decision can be made."
            )

        # Normal English prediction
        if confidence >= normal_threshold:
            return cls._automated_result(
                recommendation="Publish",
                final_status="APPROVED",
                label=label,
                confidence=confidence,
                user_explanation=(
                    f"Automatically approved and published by OpenVibe AI moderation "
                    f"({confidence:.1%} model confidence for normal English content)."
                ),
            )
        return cls._human_review_result(
            "Your submission is pending human moderation review because automated approval confidence did not meet the high-confidence threshold."
        )

    @classmethod
    def determine_action(cls, prediction: Dict[str, Any], lang_info: Dict[str, Any] = None) -> str:
        """Helper for backward compatibility returning final_status string."""
        return cls.process_moderation(prediction, lang_info)["final_status"]


PUBLIC_MODERATION_REDACTED_FIELDS: Dict[str, Any] = {
    "rejection_reason": None,
    "decision_source": None,
    "automated_decision": None,
    "human_decision": None,
    "admin_reviewed": None,
    "appeal_requested_at": None,
    "appeal_status": None,
    "appeal": None,
    "moderation_explanation": None,
}


moderation_engine = ContentModerationEngine()
