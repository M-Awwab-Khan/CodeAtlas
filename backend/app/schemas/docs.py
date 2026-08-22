import uuid

from pydantic import BaseModel


class SectionSummary(BaseModel):
    slug: str
    title: str
    state: str
    low_confidence: bool = False
    ordering: int = 0


class ChapterRead(BaseModel):
    id: uuid.UUID
    slug: str
    title: str
    kind: str
    ordering: int
    sections: list[SectionSummary]


class CitationOut(BaseModel):
    file_path: str
    start_line: int
    end_line: int
    commit_sha: str


class SectionContent(BaseModel):
    slug: str
    chapter_slug: str
    chapter_title: str
    title: str
    content_md: str
    state: str
    low_confidence: bool
    generated_at_commit: str
    generator: str
    citations: list[CitationOut]
