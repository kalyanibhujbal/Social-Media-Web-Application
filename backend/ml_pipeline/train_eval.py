import os
import json
import logging
import csv
import hashlib
from datetime import datetime, timezone
from typing import Dict, Any, List

from sklearn.model_selection import train_test_split
from sklearn.metrics import classification_report, confusion_matrix, precision_recall_fscore_support, accuracy_score

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ml_pipeline.train_eval")

EVALUATION_FILE = os.path.join(os.path.dirname(__file__), "evaluation_results.json")

class ModelTrainerEvaluator:
    """
    Evaluate the active inference service on caller-supplied labeled data.

    This class does not train a model or provide/approve a dataset. It evaluates
    the current inference service on a stratified 20% holdout and records the
    supplied dataset's filename and SHA-256 digest when results are persisted.
    """

    def __init__(self, dataset_path: str = None):
        self.dataset_path = dataset_path
        self.classes = ["Hate Speech", "Offensive", "Normal"]

    def run_benchmark(
        self,
        sample_data: List[Dict[str, str]] = None,
        *,
        persist: bool = True,
        split: str = "eval",
        normal_threshold: float = 0.85,
        offensive_threshold: float = 0.90,
        hate_threshold: float = 0.80,
    ) -> Dict[str, Any]:
        """Evaluate supplied labeled data; never manufacture a benchmark set."""
        dataset_source = "provided labeled data"
        if sample_data is None and self.dataset_path:
            with open(self.dataset_path, newline="", encoding="utf-8") as dataset_file:
                sample_data = list(csv.DictReader(dataset_file))
            dataset_source = os.path.basename(self.dataset_path)
        if not sample_data:
            raise ValueError("Provide labeled evaluation data or configure a CSV dataset_path.")
        if any(not item.get("text") or not item.get("label") for item in sample_data):
            raise ValueError("Every evaluation row must include non-empty text and label fields.")

        has_split = all("split" in item and item.get("split") for item in sample_data)
        if has_split and split:
            eval_rows = [item for item in sample_data if item.get("split") == split]
            if not eval_rows:
                raise ValueError(f"No evaluation rows found for split='{split}'.")
            test_texts = [item["text"] for item in eval_rows]
            test_labels = [item["label"] for item in eval_rows]
            evaluated_split = split
        else:
            eval_rows = list(sample_data)
            texts = [item["text"] for item in eval_rows]
            y_true = [item["label"] for item in eval_rows]
            # Hold out 20% for evaluation when no pre-defined split column exists.
            _, test_texts, _, test_labels = train_test_split(
                texts, y_true, test_size=0.2, random_state=42, stratify=y_true
            )
            evaluated_split = "holdout_20pct"

        from app.services.lang_detect import LanguageDetector
        from app.services.model_inference import inference_service

        y_pred = []
        raw_predictions = []
        for text in test_texts:
            lang = LanguageDetector.detect_language(text)
            pred = inference_service.predict(text, lang_info=lang)
            y_pred.append(pred["predicted_class"])
            raw_predictions.append((lang, pred))

        # Core 3-class supervised metrics on supported labeled categories (Hate Speech / Offensive / Normal)
        supported_pairs = [
            (yt, yp) for yt, yp in zip(test_labels, y_pred) if yt in self.classes
        ]
        sup_true = [yt for yt, _ in supported_pairs] if supported_pairs else test_labels
        sup_pred = [yp for _, yp in supported_pairs] if supported_pairs else y_pred

        acc = accuracy_score(sup_true, sup_pred)
        precision, recall, f1, _ = precision_recall_fscore_support(
            sup_true, sup_pred, labels=self.classes, average="macro", zero_division=0
        )
        conf_matrix = confusion_matrix(sup_true, sup_pred, labels=self.classes).tolist()
        class_report = classification_report(
            sup_true, sup_pred, labels=self.classes, output_dict=True, zero_division=0
        )

        # Hybrid automatic moderation routing metrics using frozen thresholds
        auto_approved_total = 0
        auto_approved_correct = 0
        auto_approved_harmful = 0
        auto_blocked_total = 0
        auto_blocked_harmful = 0
        auto_blocked_fp = 0
        human_review_total = 0
        unsupported_total = 0
        unsupported_routed_human = 0

        for yt, (lang, pred) in zip(test_labels, raw_predictions):
            supported = bool(lang.get("is_supported", False))
            if not supported:
                unsupported_total += 1
            lbl = pred.get("predicted_class") or pred.get("label")
            conf = float(pred.get("confidence", 0.0) or 0.0)
            valid = (
                supported
                and pred.get("confidence_available", False) is True
                and not pred.get("is_fallback", False)
                and not pred.get("is_low_confidence", False)
                and not pred.get("was_truncated", False)
                and lbl != "Uncertain"
            )
            if valid and lbl == "Normal" and conf >= normal_threshold:
                auto_approved_total += 1
                if yt == "Normal":
                    auto_approved_correct += 1
                else:
                    auto_approved_harmful += 1
            elif valid and lbl == "Offensive" and conf >= offensive_threshold:
                auto_blocked_total += 1
                if yt in ("Offensive", "Hate Speech"):
                    auto_blocked_harmful += 1
                else:
                    auto_blocked_fp += 1
            elif valid and lbl == "Hate Speech" and conf >= hate_threshold:
                auto_blocked_total += 1
                if yt in ("Offensive", "Hate Speech"):
                    auto_blocked_harmful += 1
                else:
                    auto_blocked_fp += 1
            else:
                human_review_total += 1
                if not supported:
                    unsupported_routed_human += 1

        total_n = len(test_labels)
        auto_decision_total = auto_approved_total + auto_blocked_total
        results = {
            "model_name": inference_service.model_name,
            "model_version": inference_service.model_version,
            "model_revision": getattr(inference_service, "model_revision", None),
            "dataset_source": dataset_source,
            "dataset_sha256": hashlib.sha256(
                "\n".join(f"{item['label']}\0{item['text']}" for item in sample_data).encode("utf-8")
            ).hexdigest(),
            "evaluated_split": evaluated_split,
            "evaluation_timestamp": datetime.now(timezone.utc).isoformat(),
            "total_eval_samples": total_n,
            "total_supervised_samples": len(sup_true),
            "thresholds_used": {
                "normal_auto_approve": normal_threshold,
                "offensive_auto_block": offensive_threshold,
                "hate_speech_auto_block": hate_threshold,
            },
            "metrics": {
                "accuracy": round(float(acc), 4),
                "macro_precision": round(float(precision), 4),
                "macro_recall": round(float(recall), 4),
                "macro_f1_score": round(float(f1), 4),
            },
            "hybrid_moderation_metrics": {
                "auto_decision_coverage": round(auto_decision_total / total_n, 4) if total_n else 0.0,
                "auto_approved_count": auto_approved_total,
                "auto_approved_correct": auto_approved_correct,
                "auto_approved_harmful_errors": auto_approved_harmful,
                "auto_approve_precision": round(auto_approved_correct / auto_approved_total, 4) if auto_approved_total else None,
                "auto_blocked_count": auto_blocked_total,
                "auto_blocked_harmful": auto_blocked_harmful,
                "auto_blocked_false_positives": auto_blocked_fp,
                "auto_block_precision": round(auto_blocked_harmful / auto_blocked_total, 4) if auto_blocked_total else None,
                "human_review_count": human_review_total,
                "human_review_rate": round(human_review_total / total_n, 4) if total_n else 0.0,
                "unsupported_language_count": unsupported_total,
                "unsupported_language_routed_to_human": unsupported_routed_human,
            },
            "confusion_matrix": {
                "labels": self.classes,
                "matrix": conf_matrix,
            },
            "class_wise_metrics": class_report,
            "known_limitations": [
                "Quoted abusive speech and strong profanity in benign frustration idioms (e.g., 'pure crap') can trigger high Offensive confidence.",
                "Some implicit or slur-heavy hate speech lacking explicit identity_attack score above 0.50 maps to Offensive (still blocked) rather than Hate Speech.",
                "Non-English, Hinglish, Marathi, Hindi, and mixed-script texts are intentionally deferred to human review because unitary/unbiased-toxic-roberta is evaluated for English only.",
            ],
            "evaluation_status": "COMPLETED",
        }

        if persist:
            with open(EVALUATION_FILE, "w", encoding="utf-8") as f:
                json.dump(results, f, indent=2)

        logger.info("Evaluation completed on %d rows (%s) for %s.", len(test_labels), evaluated_split, inference_service.model_name)
        return results

def get_latest_evaluation() -> Dict[str, Any]:
    """Return only evaluation results with labeled-dataset provenance."""
    if os.path.exists(EVALUATION_FILE):
        try:
            with open(EVALUATION_FILE, "r", encoding="utf-8") as f:
                results = json.load(f)
            if (
                results.get("evaluation_status") == "COMPLETED"
                and results.get("dataset_source")
                and results.get("dataset_sha256")
                and results.get("metrics")
                and results.get("confusion_matrix")
            ):
                return results
        except Exception:
            pass
    return {
        "evaluation_status": "NOT_AVAILABLE",
        "notice": "Model evaluation data not available."
    }

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Evaluate the active moderation model on labeled CSV data.")
    parser.add_argument("dataset_csv", help="CSV file with text and label columns")
    args = parser.parse_args()
    evaluator = ModelTrainerEvaluator(dataset_path=args.dataset_csv)
    res = evaluator.run_benchmark()
    print(json.dumps(res, indent=2))
