from pydantic import BaseModel


class SearchHit(BaseModel):
    chunk_key: str
    file_path: str
    symbol_path: str | None
    start_line: int
    end_line: int
    content: str
    score: float
    retrieval_source: str


class SearchResponse(BaseModel):
    query: str
    hits: list[SearchHit]
