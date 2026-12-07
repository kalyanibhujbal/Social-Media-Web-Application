from pydantic import BaseModel, Field
from typing import Literal, Optional, List, Dict, Any

class PostCreate(BaseModel):
    content: str = Field(..., min_length=1, max_length=2000, description="Post text content for moderation and publishing")

class PostMedia(BaseModel):
    filename: str
    url: str
    media_type: Literal["image", "video"]
    mime_type: str
    size_bytes: int = Field(ge=1)

class EventDetails(BaseModel):
    title: str
    event_date: str
    event_time: str
    location: str

class ArticleDetails(BaseModel):
    title: str

class WordAttribution(BaseModel):
    word: str
    matched_rule: str = "Keyword rule"

class XAIExplanation(BaseModel):
    method: str = "Keyword Rule Highlights"
    top_words: List[WordAttribution] = []

class AIPrediction(BaseModel):
    label: str  # "Hate Speech", "Offensive", "Normal", "Uncertain"
    predicted_class: str
    confidence: float
    confidence_level: str = "HIGH"  # "HIGH", "MEDIUM", "LOW"
    probabilities: Dict[str, float] = Field(default_factory=dict)
    is_low_confidence: bool
    confidence_available: bool = True
    is_fallback: bool = False
    prediction_source: Optional[str] = None
    uncertainty_reason: Optional[str] = None
    scores_calibrated: bool = False
    score_disclaimer: Optional[str] = None
    raw_toxicity_scores: Optional[Dict[str, float]] = None
    model_name: Optional[str] = "unitary/unbiased-toxic-roberta"
    model_version: Optional[str] = "1.0.0"
    inference_timestamp: Optional[str] = None
    explanation: Optional[XAIExplanation] = None

class HumanModerationDecision(BaseModel):
    """Public/owner-safe representation of a human moderator decision."""
    decision: Optional[str] = None  # "APPROVED", "BLOCKED", "FLAGGED_FOR_REVIEW", "MARKED_REVIEWED"
    review_action: Optional[str] = None
    reviewer_role: Optional[str] = None
    rejection_reason: Optional[str] = None
    reviewed_at: Optional[str] = None

class AutomatedModerationDecision(BaseModel):
    """Owner/admin-safe representation of an automatic moderation decision."""
    decision_id: Optional[str] = None
    decision: Optional[str] = None  # "APPROVED", "BLOCKED"
    decision_source: str = "AUTOMATIC"
    predicted_class: Optional[str] = None
    confidence: Optional[float] = None
    reason: Optional[str] = None
    decided_at: Optional[str] = None

class AppealSummary(BaseModel):
    """Owner/admin-safe appeal lifecycle summary."""
    id: str
    status: Literal["PENDING", "ACCEPTED", "REJECTED"]
    appeal_reason: Optional[str] = None
    submitted_at: Optional[str] = None
    original_decision: Optional[str] = None
    original_rejection_reason: Optional[str] = None
    resolution_reason: Optional[str] = None
    resolved_at: Optional[str] = None
    resolver_role: Optional[str] = None
    is_legacy_appeal: bool = False

class PostResponse(BaseModel):
    id: str
    author_id: str
    author_username: str
    author_full_name: Optional[str] = None
    author_avatar_url: Optional[str] = None
    content: str = ""
    content_type: Literal["POST", "EVENT", "ARTICLE"] = "POST"
    media: List[PostMedia] = Field(default_factory=list)
    event: Optional[EventDetails] = None
    article: Optional[ArticleDetails] = None
    language: str = "en"
    language_supported: Optional[bool] = None
    language_notice: Optional[str] = None
    moderation_recommendation: Optional[str] = "Publish"  # "Publish", "Manual Review", "Block"
    moderation_status: str  # "APPROVED", "FLAGGED_FOR_REVIEW", "BLOCKED"
    decision_source: Optional[str] = None  # "AUTOMATIC", "HUMAN_REQUIRED", "HUMAN", "HUMAN_APPEAL"
    moderation_explanation: Optional[str] = None
    rejection_reason: Optional[str] = None
    automated_decision: Optional[AutomatedModerationDecision] = None
    human_decision: Optional[HumanModerationDecision] = None
    admin_reviewed: Optional[bool] = None
    appeal_requested_at: Optional[str] = None
    appeal_status: Optional[str] = None
    appeal: Optional[AppealSummary] = None
    ai_prediction: Optional[AIPrediction] = None
    created_at: str
    edited_at: Optional[str] = None
    is_edited: bool = False
    like_count: int = 0
    liked_by_me: bool = False
    saved_by_me: bool = False
