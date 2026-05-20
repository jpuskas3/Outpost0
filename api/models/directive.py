from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime
from enum import Enum


class UrgencyLevel(str, Enum):
    low = "low"
    medium = "medium"
    high = "high"
    critical = "critical"


class VirtueTag(str, Enum):
    honesty = "honesty"
    precision = "precision"
    loyalty = "loyalty"
    economy = "economy"
    non_harm = "non_harm"
    accountability = "accountability"


class Directive(BaseModel):
    directive_id: Optional[str] = Field(None, description="Auto-assigned on receipt")
    user_utterance: str = Field(..., description="Verbatim user input")
    source: str = Field(..., description="voice | keyboard | schedule | sensor")
    urgency: UrgencyLevel = Field(UrgencyLevel.medium)
    deadline: Optional[datetime] = Field(None, description="When this must execute by")
    virtue_tags: List[VirtueTag] = Field(default_factory=list)
    parent_directive_id: Optional[str] = Field(None)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    domain: str = Field(..., description="business | personal | homelab")


class DirectiveResponse(BaseModel):
    directive_id: str
    status: str
    message: str
    queued_at: datetime