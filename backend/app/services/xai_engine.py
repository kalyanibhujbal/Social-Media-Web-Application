from typing import Any, Dict

from app.services.model_inference import find_rule_matches


class XAIEngine:
    """Return keyword and phrase rule matches as indicators, not model explanations."""

    @staticmethod
    def explain(
        text: str,
        label: str,
        probabilities: Dict[str, float],
        *,
        is_fallback: bool = False,
    ) -> Dict[str, Any]:
        if not text or not text.strip():
            return {
                "method": "Keyword Rule Highlights",
                "is_available": False,
                "summary": "No keyword-rule highlights are available for this text.",
                "top_words": [],
                "warning_notice": None,
            }

        matches = [
            {"word": item["word"], "matched_rule": item["matched_rule"]}
            for item in find_rule_matches(text)
        ]

        if matches:
            summary = "These terms matched keyword rules. This does not explain or prove the model prediction."
        else:
            summary = "No keyword-rule highlights are available for this text."

        return {
            "method": "Keyword Rule Highlights",
            "is_available": bool(matches),
            "summary": summary,
            "top_words": matches[:5],
            "warning_notice": (
                "Keyword matches are heuristic indicators, not causal model explanations or conclusive proof of a policy violation."
                if matches else None
            ),
        }


xai_engine = XAIEngine()
