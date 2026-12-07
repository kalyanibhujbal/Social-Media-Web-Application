from pydantic import BaseModel, Field, field_validator
from typing import Optional, List, Dict, Any, Literal
from app.schemas.post import AIPrediction

class AnalyzeRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)
    include_explanation: bool = True

    @field_validator("text")
    @classmethod
    def reject_blank_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Text cannot be empty.")
        return value

class AnalyzeResponse(BaseModel):
    text: str
    detected_language: str
    language_supported: bool = False
    language_notice: Optional[str] = None
    prediction: AIPrediction
    action_recommendation: str  # "APPROVED", "FLAGGED_FOR_REVIEW", "BLOCKED"
    decision_source: Optional[str] = None  # "AUTOMATIC", "HUMAN_REQUIRED"
    user_explanation: Optional[str] = None

class AdminReviewAction(BaseModel):
    action: str  # APPROVED, BLOCKED, FLAGGED_FOR_REVIEW, MARK_REVIEWED (+ aliases)
    confirm_action: bool = False
    rejection_reason: Optional[str] = Field(None, max_length=500)

class AuditLogResponse(BaseModel):
    id: str
    actor_id: str
    actor_role: str
    event_type: str
    resource_id: Optional[str] = None
    timestamp: str

class ConsentRequest(BaseModel):
    analytics_cookies: bool = False
    policy_version: str = Field("1.0", max_length=20)

class PrivacyRequestCreate(BaseModel):
    request_type: Literal["CORRECT", "DELETE", "WITHDRAW_CONSENT", "PROCESSING_QUESTION", "PRIVACY_CONCERN"]
    description: Optional[str] = Field(None, max_length=2000)

class PrivacyRequestResponse(BaseModel):
    id: str
    request_type: str
    description: Optional[str] = None
    status: str
    response: Optional[str] = None
    created_at: str
    resolved_at: Optional[str] = None

class PrivacyRequestStatusUpdate(BaseModel):
    status: Literal["RESOLVED", "DECLINED"]
    response: str = Field(..., min_length=2, max_length=1000)

class DeleteAccountRequest(BaseModel):
    confirm_deletion: bool = False

class AppealRequest(BaseModel):
    reason: str = Field(..., min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def validate_appeal_reason(cls, value: str) -> str:
        import re
        cleaned = re.sub(r"[\x00-\x1f\x7f]", " ", value or "")
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if len(cleaned) < 5:
            raise ValueError("Enter a clear appeal reason of at least 5 characters.")
        return cleaned


class AdminAppealDecisionAction(BaseModel):
    action: str  # ACCEPT / REJECT (or ACCEPTED / REJECTED)
    confirm_action: bool = False
    decision_reason: Optional[str] = Field(None, max_length=500)


class AdminAppealItem(BaseModel):
    """Admin/moderator view of an appeal without exposing user IDs or internal reviewer IDs."""
    id: str
    content_id: str
    content_type: Literal["post", "comment"]
    content: str
    content_moderation_status: str
    ai_prediction: Optional[Dict[str, Any]] = None
    moderation_recommendation: Optional[str] = None
    original_decision: Optional[str] = None
    original_review_action: Optional[str] = None
    original_reviewer_role: Optional[str] = None
    original_reviewed_at: Optional[str] = None
    original_rejection_reason: Optional[str] = None
    appeal_reason: Optional[str] = None
    submitted_at: str
    status: Literal["PENDING", "ACCEPTED", "REJECTED"]
    resolution_reason: Optional[str] = None
    resolved_at: Optional[str] = None
    resolver_role: Optional[str] = None
    is_legacy_appeal: bool = False
    moderation_history: List[Dict[str, Any]] = Field(default_factory=list)
