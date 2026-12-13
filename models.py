from pydantic import BaseModel, Field, field_validator
from typing import Optional, List, Literal
from datetime import date, datetime, timezone
import re

Priority = Literal["low", "medium", "high"]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_due_date(v):
    if v is None:
        return None
    if isinstance(v, date) and not isinstance(v, datetime):
        return datetime(v.year, v.month, v.day)
    if isinstance(v, str):
        stripped = v.strip()
        if stripped == "":
            return None
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", stripped):
            return datetime.strptime(stripped, "%Y-%m-%d")
        return stripped
    return v


def _strip_title(v):
    if isinstance(v, str):
        return v.strip()
    return v


def _normalize_tags(v):
    if not isinstance(v, list):
        return v
    seen = set()
    normalized = []
    for item in v:
        if not isinstance(item, str):
            return v
        cleaned = item.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            normalized.append(cleaned)
    return normalized


class TodoBase(BaseModel):
    title: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = Field(None, max_length=500)
    completed: bool = Field(default=False)
    priority: Priority = Field(default="medium")
    due_date: Optional[datetime] = None
    tags: List[str] = Field(default_factory=list)

    @field_validator('title', mode='before')
    @classmethod
    def validate_title(cls, v):
        return _strip_title(v)

    @field_validator('tags', mode='before')
    @classmethod
    def validate_tags(cls, v):
        return _normalize_tags(v)

    @field_validator('due_date', mode='before')
    @classmethod
    def validate_due_date(cls, v):
        return _parse_due_date(v)

class TodoCreate(TodoBase):
    pass

class TodoUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=100)
    description: Optional[str] = Field(None, max_length=500)
    completed: Optional[bool] = None
    priority: Optional[Priority] = None
    due_date: Optional[datetime] = None
    tags: Optional[List[str]] = None

    @field_validator('title', mode='before')
    @classmethod
    def validate_title(cls, v):
        return _strip_title(v)

    @field_validator('tags', mode='before')
    @classmethod
    def validate_tags(cls, v):
        return _normalize_tags(v)

    @field_validator('due_date', mode='before')
    @classmethod
    def validate_due_date(cls, v):
        return _parse_due_date(v)

    @field_validator('title', 'completed', 'priority', 'tags')
    @classmethod
    def validate_non_nullable_fields(cls, v, info):
        if v is None:
            if info.field_name == 'priority':
                raise ValueError('Priority must be one of: low, medium, high')
            raise ValueError(f'{info.field_name} cannot be null')
        return v

class Todo(TodoBase):
    id: Optional[str] = Field(default=None, alias="_id")
    created_at: datetime = Field(default_factory=_utc_now)
    updated_at: datetime = Field(default_factory=_utc_now)

    model_config = {
        "populate_by_name": True,
        "arbitrary_types_allowed": True
    }

class TodoResponse(BaseModel):
    id: str
    title: str
    description: Optional[str]
    completed: bool
    priority: Priority
    due_date: Optional[datetime]
    tags: List[str]
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
