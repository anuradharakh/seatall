from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator


class PlanStatus(StrEnum):
    COLLECTING = "collecting"
    VOTING = "voting"
    FINALIZED = "finalized"
    CANCELLED = "cancelled"


class ResponseStatus(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    MAYBE = "maybe"
    DECLINED = "declined"


class VoteValue(StrEnum):
    PREFERRED = "preferred"
    ACCEPTABLE = "acceptable"
    NO = "no"


class CurrentIdentity(BaseModel):
    model_config = ConfigDict(frozen=True)

    subject: str
    email: EmailStr
    display_name: str | None = None
    scopes: frozenset[str] = frozenset()


class AvailabilitySlotInput(BaseModel):
    start: datetime
    end: datetime

    @model_validator(mode="after")
    def validate_range(self) -> "AvailabilitySlotInput":
        if self.end <= self.start:
            raise ValueError("Availability end must be later than start")
        if self.start.tzinfo is None or self.end.tzinfo is None:
            raise ValueError("Availability values must include a timezone offset")
        return self


class ToolResponse(BaseModel):
    ok: bool = True
    message: str | None = None
    data: dict | list | None = None


class GroupCreateInput(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    member_emails: list[EmailStr] = Field(default_factory=list, max_length=30)


class PlanCreateInput(BaseModel):
    title: str = Field(min_length=2, max_length=150)
    group_id: str | None = None
    participant_emails: list[EmailStr] = Field(default_factory=list, max_length=30)
    activity_type: str = Field(default="restaurant", pattern="^(restaurant|event|restaurant_event)$")
    location: str = Field(default="Chicago, IL", min_length=2, max_length=200)
    start_at: datetime | None = None
    end_at: datetime | None = None
    budget_per_person: float | None = Field(default=None, ge=0, le=10000)
    notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def validate_plan(self) -> "PlanCreateInput":
        if not self.group_id and not self.participant_emails:
            raise ValueError("Provide group_id or at least one participant email")
        if self.start_at and self.start_at.tzinfo is None:
            raise ValueError("start_at must include a timezone offset")
        if self.end_at and self.end_at.tzinfo is None:
            raise ValueError("end_at must include a timezone offset")
        if self.start_at and self.end_at and self.end_at <= self.start_at:
            raise ValueError("end_at must be later than start_at")
        return self
