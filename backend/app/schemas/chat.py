import uuid
from datetime import datetime

from pydantic import BaseModel


class SessionCreate(BaseModel):
    title: str | None = None


class ChatSessionRead(BaseModel):
    id: uuid.UUID
    repo_id: uuid.UUID
    title: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class CitationOut(BaseModel):
    path: str
    start: int
    end: int


class ChatMessageRead(BaseModel):
    id: uuid.UUID
    role: str
    content: str
    answered_at_commit: str | None
    confidence: str | None
    created_at: datetime

    model_config = {"from_attributes": True}
