import html
import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from app.core.config import settings

logger = logging.getLogger(__name__)

CLASSES = ["Hate Speech", "Offensive", "Normal", "Uncertain"]

# Toxicity output heads from unitary/unbiased-toxic-roberta (labels 0..6).
# Identity-mention auxiliary heads (7..15: male, female, christian, jewish,
# muslim, black, white, homosexual_gay_or_lesbian, psychiatric_or_mental_illness)
# must NEVER be used as evidence of harmful content.
TOXICITY_LABELS = (
    "toxicity",
    "severe_toxicity",
    "obscene",
    "identity_attack",
    "insult",
    "threat",
    "sexual_explicit",
)
OFFENSIVE_SIGNAL_LABELS = (
    "toxicity",
    "severe_toxicity",
    "obscene",
    "insult",
    "threat",
    "sexual_explicit",
)
IDENTITY_MENTION_LABELS = frozenset({
    "male",
    "female",
    "homosexual_gay_or_lesbian",
    "christian",
    "jewish",
    "muslim",
    "black",
    "white",
    "psychiatric_or_mental_illness",
})
SCORE_DISCLAIMER = (
    "Uncalibrated multi-label sigmoid scores; provisional thresholds require dataset evaluation before auto-moderation."
)
MAX_SINGLE_PASS_CHUNKS = 16

# Single-word lexical indicators (kept separate from multi-word phrases)
HATE_KEYWORDS = {
    "kill", "die", "scum", "trash", "exterminate", "subhuman", "racist", "nazi",
    "terrorist", "hate", "slur", "destroy", "violence", "genocide", "vermin",
}
OFFENSIVE_KEYWORDS = {
    "stupid", "idiot", "dumb", "jerk", "fool", "ugly", "bitch",
    "bastard", "crap", "damn", "horrible", "annoying", "garbage",
}

HATE_PHRASES = (
    "wipe out",
    "burn down",
    "get rid of",
    "subhuman scum",
    "death to",
    "go back to",
)
OFFENSIVE_PHRASES = (
    "shut up",
    "piece of trash",
    "piece of garbage",
    "full of crap",
)

# Protected religious and identity terms only signal hate speech when paired
# with hostile, dehumanizing, or exclusionary predicates in the same clause.
PROTECTED_GROUP_TERMS = (
    "muslim", "muslims", "islam", "islamic",
    "christian", "christians", "christianity",
    "jew", "jews", "jewish", "judaism",
    "hindu", "hindus", "hinduism",
    "sikh", "sikhs", "sikhism",
    "buddhist", "buddhists", "buddhism",
    "catholic", "catholics", "protestant", "protestants",
    "atheist", "atheists",
    "immigrant", "immigrants", "refugee", "refugees",
    "minority", "minorities", "lgbt", "lgbtq",
    "gay", "gays", "lesbian", "lesbians", "transgender",
    "black people", "white people", "asian people", "brown people",
)

_GROUP_ALT = "|".join(re.escape(term) for term in sorted(PROTECTED_GROUP_TERMS, key=len, reverse=True))
_DEHUMANIZING_ALT = "|".join((
    "evil", "dangerous", "parasite", "parasites", "cancer", "plague", "disease",
    "animal", "animals", "cockroach", "cockroaches", "rat", "rats", "dog", "dogs",
    "savage", "savages", "inferior", "monster", "monsters", "criminal", "criminals",
    "threat", "threats", "poison", "filth", "terrorists", "invaders", "ruining",
    "destroying",
))
_EXCLUSION_PATTERNS = (
    re.compile(
        rf"\b(?P<phrase>(?:(?:all|every|these|those|the)\s+)?(?:{_GROUP_ALT})\b(?:\s+\w+){{0,3}}?\s+"
        rf"(?:(?:should|must|need\s+to|ought\s+to)\s+(?:be\s+)?(?:banned|deported|expelled|kicked\s+out|driven\s+out|removed|excluded|leave)"
        rf"|(?:do\s+not|don't|dont)\s+belong|(?:are|is)\s+(?:not\s+welcome|banned)|have\s+no\s+place|(?:must|should)\s+leave|get\s+out))\b"
    ),
    re.compile(
        rf"\b(?P<phrase>(?:death\s+to|ban\s+(?:all\s+)?|expel\s+(?:all\s+)?|deport\s+(?:all\s+)?|get\s+rid\s+of\s+(?:all\s+)?|wipe\s+out\s+(?:all\s+)?|hate\s+(?:all\s+)?)"
        rf"(?:the\s+)?(?:{_GROUP_ALT}))\b"
    ),
)
_DEHUMANIZING_PATTERN = re.compile(
    rf"\b(?P<phrase>(?:(?:all|every|these|those|the)\s+)?(?:{_GROUP_ALT})\b(?:\s+\w+){{0,3}}?\s+"
    rf"(?:are|is|were|was)\s+(?!not\b|never\b)(?:\w+\s+){{0,2}}?(?:{_DEHUMANIZING_ALT}))\b"
)
_PROTECTIVE_HATE_PATTERN = re.compile(
    r"\b(?:against|stop|oppose|condemn|combat|fight|end|no|anti[\s-]+)\s+(?:\w+\s+){0,2}?hate\b|\bhate\s+crimes?\b"
)


def _compile_phrase_pattern(phrase: str) -> re.Pattern[str]:
    return re.compile(r"\b" + r"\s+".join(re.escape(part) for part in phrase.split()) + r"\b")


_HATE_PHRASE_PATTERNS = [(phrase, _compile_phrase_pattern(phrase)) for phrase in HATE_PHRASES]
_OFFENSIVE_PHRASE_PATTERNS = [(phrase, _compile_phrase_pattern(phrase)) for phrase in OFFENSIVE_PHRASES]


def find_rule_matches(text: str) -> List[Dict[str, str]]:
    """Return deduplicated keyword, multi-word phrase, and group-targeted hate matches."""
    if not text or not text.strip():
        return []

    unescaped = re.sub(r"&(?:amp;)?(?:#?x0*27|#0*39|apos);", "'", text, flags=re.IGNORECASE)
    unescaped = html.unescape(html.unescape(unescaped))
    normalized = re.sub(r"\s+", " ", unescaped.lower()).strip()
    matches: List[Dict[str, str]] = []
    seen = set()

    def _add(term: str, rule: str, severity: str) -> None:
        key = (term, severity)
        if key in seen:
            return
        seen.add(key)
        matches.append({"word": term, "matched_rule": rule, "severity": severity})

    for clause in re.split(r"[.!?;,\n]+", normalized):
        clause = clause.strip()
        if not clause:
            continue
        for pattern in (*_EXCLUSION_PATTERNS, _DEHUMANIZING_PATTERN):
            for hit in pattern.finditer(clause):
                _add(hit.group("phrase"), "Group-targeted hate pattern", "Hate Speech")

    for phrase, pattern in _HATE_PHRASE_PATTERNS:
        if pattern.search(normalized):
            _add(phrase, "Hate Speech phrase", "Hate Speech")

    for phrase, pattern in _OFFENSIVE_PHRASE_PATTERNS:
        if pattern.search(normalized):
            _add(phrase, "Offensive phrase", "Offensive")

    scrubbed_hate = _PROTECTIVE_HATE_PATTERN.sub(" ", normalized)
    tokens = re.findall(r"\b\w+\b", normalized)
    hate_tokens = set(re.findall(r"\b\w+\b", scrubbed_hate))
    for token in tokens:
        if token in HATE_KEYWORDS and token in hate_tokens:
            _add(token, "Hate Speech keyword", "Hate Speech")
        elif token in OFFENSIVE_KEYWORDS:
            _add(token, "Offensive keyword", "Offensive")

    return matches


class ModelInferenceService:
    """
    Module 4: Dedicated CPU Toxicity & Hate Speech Classifier with fail-safe heuristic fallback.

    Uses unitary/unbiased-toxic-roberta multi-label sigmoid scores:
    - identity_attack -> Hate Speech
    - toxicity / severe_toxicity / obscene / insult / threat / sexual_explicit -> Offensive
    - borderline / ambiguous / truncated / failed -> Uncertain
    - low toxicity across all toxicity heads -> Normal
    """

    def __init__(self):
        self.model_name = getattr(settings, "DEFAULT_MODEL_NAME", "unitary/unbiased-toxic-roberta")
        self.model_revision = getattr(settings, "MODEL_REVISION", None)
        self.model_version = f"rev-{self.model_revision[:8]}" if self.model_revision else "1.0.0"
        self.pipeline = None
        self.is_loaded = False
        self._init_model()

    def _init_model(self):
        """Initialize offline Hugging Face Transformer pipeline on CPU without remote code."""
        try:
            from pathlib import Path
            from huggingface_hub import snapshot_download
            from transformers import AutoModelForSequenceClassification, AutoTokenizer, pipeline

            model_source = settings.DEFAULT_MODEL_NAME
            load_kwargs: Dict[str, Any] = {
                "local_files_only": settings.MODEL_LOCAL_FILES_ONLY,
                "trust_remote_code": False,
            }
            if settings.MODEL_LOCAL_FILES_ONLY and not Path(model_source).exists():
                snapshot_kwargs: Dict[str, Any] = {"local_files_only": True}
                if settings.MODEL_REVISION:
                    snapshot_kwargs["revision"] = settings.MODEL_REVISION
                model_source = snapshot_download(model_source, **snapshot_kwargs)
            elif settings.MODEL_REVISION:
                load_kwargs["revision"] = settings.MODEL_REVISION

            tokenizer = AutoTokenizer.from_pretrained(model_source, **load_kwargs)
            model = AutoModelForSequenceClassification.from_pretrained(model_source, **load_kwargs)
            self.pipeline = pipeline(
                "text-classification",
                model=model,
                tokenizer=tokenizer,
                device=-1,
                top_k=None,
                function_to_apply="sigmoid",
                truncation=True,
                max_length=512,
            )
            self.is_loaded = True
            self.model_name = settings.DEFAULT_MODEL_NAME
            commit_hash = settings.MODEL_REVISION or getattr(model.config, "_commit_hash", None)
            if commit_hash:
                self.model_revision = commit_hash
                self.model_version = f"rev-{commit_hash[:8]}"
            logger.info(
                "Loaded Transformer Model: %s (%s) on CPU (local_files_only=%s).",
                self.model_name,
                self.model_version,
                settings.MODEL_LOCAL_FILES_ONLY,
            )
        except Exception as e:
            logger.warning(
                "Transformer pipeline unavailable (%s); using the heuristic fallback.",
                type(e).__name__,
            )
            self.pipeline = None
            self.is_loaded = False
            self.model_name = "heuristic-fallback"
            self.model_version = "1.0.0"

    @staticmethod
    def _normalize_for_model(text: str) -> str:
        unescaped = re.sub(r"&(?:amp;)?(?:#?x0*27|#0*39|apos);", "'", text, flags=re.IGNORECASE)
        unescaped = html.unescape(html.unescape(unescaped))
        return re.sub(r"\s+", " ", unescaped).strip()

    @staticmethod
    def _split_chunks(text: str, max_chars: int = 512) -> tuple[List[str], bool]:
        if len(text) <= max_chars:
            return [text], False

        raw_segments = [
            seg.strip()
            for seg in re.split(r"(?<=[.!?])\s+|\n+", text)
            if seg and seg.strip()
        ]
        if not raw_segments:
            raw_segments = [text]

        chunks: List[str] = []
        for segment in raw_segments:
            remaining = segment
            while len(remaining) > max_chars:
                split_at = remaining.rfind(" ", 0, max_chars + 1)
                if split_at <= 0:
                    split_at = max_chars
                chunks.append(remaining[:split_at].strip())
                remaining = remaining[split_at:].strip()
            if remaining:
                chunks.append(remaining)

        unique_chunks = list(dict.fromkeys(chunk for chunk in chunks if chunk))
        was_truncated = len(unique_chunks) > MAX_SINGLE_PASS_CHUNKS or len(text) > 4096
        return unique_chunks[:MAX_SINGLE_PASS_CHUNKS], was_truncated

    @staticmethod
    def _uncertain_fallback_result(
        *,
        label: str = "Uncertain",
        reason: str = "Transformer model unavailable; fallback predictions require human review.",
    ) -> Dict[str, Any]:
        """Return an explicitly uncalibrated fallback prediction routed to human review."""
        return {
            "label": label,
            "predicted_class": label,
            "top_prediction": label,
            "confidence": 0.0,
            "confidence_level": "LOW",
            "is_low_confidence": True,
            "confidence_available": False,
            "is_fallback": True,
            "prediction_source": "heuristic_fallback",
            "uncertainty_reason": reason,
            "scores_calibrated": False,
            "score_disclaimer": SCORE_DISCLAIMER,
            "raw_toxicity_scores": None,
            "probabilities": {},
            "model_name": "heuristic-fallback",
            "model_version": "1.0.0",
            "inference_timestamp": datetime.now(timezone.utc).isoformat(),
        }

    def unsupported_language_result(self, lang_info: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Return an uncertain result without running the English model on unsupported languages."""
        lang_label = (lang_info or {}).get("name") or (lang_info or {}).get("code") or "Unknown / Unsupported"
        notice = (lang_info or {}).get("notice")
        reason = (
            f"{notice} Detected language: {lang_label}. Automated confidence is unavailable."
            if notice
            else f"Detected language ({lang_label}) is not supported by the English moderation model; automated confidence is unavailable."
        )
        return {
            "label": "Uncertain",
            "predicted_class": "Uncertain",
            "top_prediction": "Uncertain",
            "confidence": 0.0,
            "confidence_level": "LOW",
            "is_low_confidence": True,
            "confidence_available": False,
            "is_fallback": False,
            "prediction_source": "unsupported_language",
            "uncertainty_reason": reason,
            "scores_calibrated": False,
            "score_disclaimer": SCORE_DISCLAIMER,
            "raw_toxicity_scores": None,
            "probabilities": {},
            "model_name": self.model_name,
            "model_version": self.model_version,
            "inference_timestamp": datetime.now(timezone.utc).isoformat(),
        }

    def _predict_chunk(self, chunk_text: str) -> Dict[str, Any]:
        raw = self.pipeline(chunk_text)
        entries = raw[0] if raw and isinstance(raw[0], list) else raw
        if not isinstance(entries, list):
            raise ValueError("Unexpected pipeline output structure.")

        score_map: Dict[str, float] = {}
        for item in entries:
            if isinstance(item, dict) and "label" in item and "score" in item:
                score_map[str(item["label"])] = float(item["score"])

        if "toxicity" not in score_map or "identity_attack" not in score_map:
            raise ValueError("Missing expected toxicity/identity_attack labels.")

        # Ignore IDENTITY_MENTION_LABELS (7..15) so benign identity mentions are never penalized.
        raw_toxicity_scores = {
            lbl: round(max(0.0, min(1.0, score_map.get(lbl, 0.0))), 4)
            for lbl in TOXICITY_LABELS
        }
        identity_attack_score = raw_toxicity_scores["identity_attack"]
        offensive_score = max(raw_toxicity_scores[lbl] for lbl in OFFENSIVE_SIGNAL_LABELS)
        max_toxic_score = max(identity_attack_score, offensive_score)
        normal_score = round(max(0.0, 1.0 - max_toxic_score), 4)

        uncertainty_reason: Optional[str] = None
        if identity_attack_score >= settings.IDENTITY_ATTACK_THRESHOLD_HATE:
            label = "Hate Speech"
            confidence = round(identity_attack_score, 4)
            force_low_conf = False
        elif offensive_score >= settings.OFFENSIVE_TOXICITY_THRESHOLD:
            label = "Offensive"
            confidence = round(offensive_score, 4)
            force_low_conf = False
        elif (
            max_toxic_score >= settings.UNCERTAIN_TOXICITY_THRESHOLD
            or identity_attack_score >= settings.IDENTITY_ATTACK_THRESHOLD_UNCERTAIN
        ):
            label = "Uncertain"
            confidence = round(max_toxic_score, 4)
            force_low_conf = True
            uncertainty_reason = "Ambiguous or borderline multi-label toxicity score; routed for human review."
        else:
            label = "Normal"
            confidence = normal_score
            force_low_conf = False

        probs = {
            "Hate Speech": identity_attack_score,
            "Offensive": round(offensive_score, 4),
            "Normal": normal_score,
        }

        if force_low_conf or confidence < settings.CONFIDENCE_THRESHOLD_LOW:
            confidence_level = "LOW"
            is_low_confidence = True
        elif confidence >= settings.CONFIDENCE_THRESHOLD_HIGH:
            confidence_level = "HIGH"
            is_low_confidence = False
        else:
            confidence_level = "MEDIUM"
            is_low_confidence = False

        return {
            "label": label,
            "predicted_class": label,
            "top_prediction": label,
            "confidence": confidence,
            "confidence_level": confidence_level,
            "is_low_confidence": is_low_confidence,
            "confidence_available": True,
            "is_fallback": False,
            "prediction_source": "transformer",
            "uncertainty_reason": uncertainty_reason,
            "scores_calibrated": False,
            "score_disclaimer": SCORE_DISCLAIMER,
            "raw_toxicity_scores": raw_toxicity_scores,
            "probabilities": probs,
            "model_name": self.model_name,
            "model_version": self.model_version,
            "inference_timestamp": datetime.now(timezone.utc).isoformat(),
        }

    def predict(self, text: str, *, lang_info: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Perform text classification.

        Unsupported languages never invoke the English transformer model and
        always return Uncertain with unavailable confidence. When the transformer
        model is unavailable, heuristic rules never emit fabricated probabilities.
        """
        if lang_info is not None and not lang_info.get("is_supported", True):
            return self.unsupported_language_result(lang_info)

        if not text or not text.strip():
            if not (self.is_loaded and self.pipeline):
                return self._uncertain_fallback_result(
                    reason="No text provided while transformer model is unavailable."
                )
            return {
                "label": "Uncertain",
                "predicted_class": "Uncertain",
                "top_prediction": "Uncertain",
                "confidence": 0.0,
                "confidence_level": "LOW",
                "is_low_confidence": True,
                "confidence_available": False,
                "is_fallback": False,
                "prediction_source": "transformer",
                "uncertainty_reason": "Empty or whitespace-only text cannot be verified automatically.",
                "scores_calibrated": False,
                "score_disclaimer": SCORE_DISCLAIMER,
                "raw_toxicity_scores": None,
                "probabilities": {},
                "model_name": self.model_name,
                "model_version": self.model_version,
                "inference_timestamp": datetime.now(timezone.utc).isoformat(),
            }

        rule_matches = find_rule_matches(text)
        hate_matches = [m for m in rule_matches if m["severity"] == "Hate Speech"]
        offensive_matches = [m for m in rule_matches if m["severity"] == "Offensive"]

        if not (self.is_loaded and self.pipeline):
            if hate_matches:
                return self._uncertain_fallback_result(
                    label="Hate Speech",
                    reason="Matched heuristic hate-speech rule while transformer model is unavailable; routed for human review.",
                )
            if offensive_matches:
                return self._uncertain_fallback_result(
                    label="Offensive",
                    reason="Matched heuristic offensive-language rule while transformer model is unavailable; routed for human review.",
                )
            return self._uncertain_fallback_result()

        model_input = self._normalize_for_model(text)
        chunks, was_truncated = self._split_chunks(model_input)
        severity_rank = {"Normal": 0, "Uncertain": 1, "Offensive": 2, "Hate Speech": 3}

        try:
            chunk_results = [self._predict_chunk(chunk) for chunk in chunks]
        except Exception as exc:
            logger.warning("Transformer inference failed (%s); returning uncertain fallback.", type(exc).__name__)
            return self._uncertain_fallback_result(
                reason="Transformer inference failed; routed for human review."
            )

        best = max(
            chunk_results,
            key=lambda item: (severity_rank.get(item["label"], 0), item["confidence"]),
        )

        # Safety guards: uninspected tail text or hate-rule disagreement must not return Normal.
        if was_truncated and best["label"] == "Normal":
            best = {
                **best,
                "label": "Uncertain",
                "predicted_class": "Uncertain",
                "top_prediction": "Uncertain",
                "confidence": 0.0,
                "confidence_level": "LOW",
                "is_low_confidence": True,
                "uncertainty_reason": "Text exceeded safe single-pass length; routed for human review.",
            }
        elif best["label"] == "Normal" and hate_matches:
            best = {
                **best,
                "label": "Uncertain",
                "predicted_class": "Uncertain",
                "top_prediction": "Uncertain",
                "confidence": 0.0,
                "confidence_level": "LOW",
                "is_low_confidence": True,
                "uncertainty_reason": "Heuristic hate-speech indicator matched despite low model score; routed for human review.",
            }

        return best

inference_service = ModelInferenceService()
