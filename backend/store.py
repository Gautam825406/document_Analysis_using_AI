from dataclasses import dataclass, field
from typing import Dict, List

import numpy as np
from fastapi import HTTPException


@dataclass
class DocumentSession:
    doc_id: str
    filename: str
    cleaned_text: str
    pages: List[str]
    chunks: List[str]
    chunk_pages: List[int]
    embeddings: np.ndarray
    index: object
    created_at: float = field(default=0.0)


DOCUMENT_STORE: Dict[str, DocumentSession] = {}


def save_document(session: DocumentSession) -> None:
    DOCUMENT_STORE[session.doc_id] = session


def get_document(doc_id: str) -> DocumentSession:
    session = DOCUMENT_STORE.get(doc_id)
    if session is None:
        raise HTTPException(
            status_code=404,
            detail="Document not found or session expired. Please re-upload.",
        )
    return session
