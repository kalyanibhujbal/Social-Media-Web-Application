from pydantic import BaseModel, Field
from typing import Optional, List
from app.schemas.post import AIPrediction, AppealSummary, AutomatedModerationDecision, HumanModerationDecision

class CommentCreate(BaseModel):
    post_id: str = Field(..., description="Target post ID")
    content: str = Field(..., min_length=1, max_length=1000, description="Comment text content")
    parent_comment_id: Optional[str] = Field(None, min_length=1, max_length=80, description="Comment being replied to")

class CommentResponse(BaseModel):
    id: str
    post_id: str
    parent_comment_id: Optional[str] = None
    author_id: str
    author_username: str
    author_full_name: Optional[str] = None
    author_avatar_url: Optional[str] = None
    content: str
    language: str
    language_supported: Optional[bool] = None
    language_notice: Optional[str] = None
    moderation_recommendation: Optional[str] = None
    moderation_status: str
    decision_source: Optional[str] = None
    moderation_explanation: Optional[str] = None
    rejection_reason: Optional[str] = None
    automated_decision: Optional[AutomatedModerationDecision] = None
    human_decision: Optional[HumanModerationDecision] = None
    admin_reviewed: Optional[bool] = None
    appeal_requested_at: Optional[str] = None
    appeal_status: Optional[str] = None
    appeal: Optional[AppealSummary] = None
    ai_prediction: AIPrediction
    created_at: str
    like_count: int = 0
    liked_by_me: bool = False
