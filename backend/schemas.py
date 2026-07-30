from typing import List

from pydantic import BaseModel, Field


class UploadResponse(BaseModel):
    doc_id: str
    filename: str
    num_pages: int
    num_chunks: int
    char_count: int


class SourceChunk(BaseModel):
    chunk_id: int
    page: int
    text: str
    score: float


class AskRequest(BaseModel):
    doc_id: str
    question: str
    top_k: int = 5


class AskResponse(BaseModel):
    answer: str
    sources: List[SourceChunk]


class SummaryRequest(BaseModel):
    doc_id: str


class SummaryResponse(BaseModel):
    summary: str


class KeywordsRequest(BaseModel):
    doc_id: str
    max_keywords: int = Field(default=15, ge=1, le=50)


class KeywordsResponse(BaseModel):
    keywords: List[str]


class FaqItem(BaseModel):
    question: str
    answer: str


class FaqsRequest(BaseModel):
    doc_id: str
    num_faqs: int = Field(default=5, ge=1, le=20)


class FaqsResponse(BaseModel):
    faqs: List[FaqItem]


class EntityItem(BaseModel):
    text: str
    type: str


class EntitiesRequest(BaseModel):
    doc_id: str


class EntitiesResponse(BaseModel):
    entities: List[EntityItem]


class HealthResponse(BaseModel):
    status: str
    openai_key_configured: bool
