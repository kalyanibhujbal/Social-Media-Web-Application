from fastapi import APIRouter, Depends, Request
from app.schemas.moderation import AnalyzeRequest, AnalyzeResponse
from app.schemas.post import AIPrediction, XAIExplanation, WordAttribution
from app.services.preprocessing import TextPreprocessor
from app.services.lang_detect import LanguageDetector
from app.services.model_inference import inference_service
from app.services.xai_engine import xai_engine
from app.services.moderation_engine import moderation_engine
from app.middleware.rate_limit import rate_limit_check

router = APIRouter()

@router.post("/analyze", response_model=AnalyzeResponse)
async def analyze_text(req: AnalyzeRequest, request: Request):
    """Interactive AI & XAI Text Moderation Sandbox."""
    client_ip = request.client.host if request.client else "unknown"
    rate_limit_check(client_ip, max_requests=30, window_seconds=60)
    preproc = TextPreprocessor.process(req.text)
    lang = LanguageDetector.verify_chunks_language(
        req.text,
        LanguageDetector.detect_language(req.text),
    )
    if not lang.get("is_supported", True):
        prediction = inference_service.unsupported_language_result(lang)
    else:
        prediction = inference_service.predict(preproc["model_text"])

    explanation = None
    if req.include_explanation:
        xai_res = xai_engine.explain(
            text="" if not lang.get("is_supported", True) else preproc["model_text"],
            label=prediction["label"],
            probabilities=prediction["probabilities"],
            is_fallback=prediction.get("is_fallback", False),
        )
        explanation = XAIExplanation(
            method=xai_res["method"],
            top_words=[WordAttribution(**item) for item in xai_res["top_words"]]
        )

    mod_res = moderation_engine.process_moderation(prediction, lang_info=lang)
    action = mod_res["final_status"]

    ai_pred = AIPrediction(
        label=prediction["predicted_class"],
        predicted_class=prediction["predicted_class"],
        confidence=prediction["confidence"],
        confidence_level=prediction["confidence_level"],
        probabilities=prediction["probabilities"],
        is_low_confidence=prediction["is_low_confidence"],
        confidence_available=prediction.get("confidence_available", True),
        is_fallback=prediction.get("is_fallback", False),
        prediction_source=prediction.get("prediction_source"),
        uncertainty_reason=prediction.get("uncertainty_reason"),
        scores_calibrated=prediction.get("scores_calibrated", False),
        score_disclaimer=prediction.get("score_disclaimer"),
        raw_toxicity_scores=prediction.get("raw_toxicity_scores"),
        model_name=prediction["model_name"],
        model_version=prediction["model_version"],
        inference_timestamp=prediction["inference_timestamp"],
        explanation=explanation
    )

    return AnalyzeResponse(
        text=req.text,
        detected_language=lang["name"],
        language_supported=lang["is_supported"],
        language_notice=lang.get("notice"),
        prediction=ai_pred,
        action_recommendation=action,
        decision_source=mod_res.get("decision_source"),
        user_explanation=mod_res.get("user_explanation"),
    )
