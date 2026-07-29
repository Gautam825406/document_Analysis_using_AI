from typing import Dict, List

import numpy as np

from backend.config import settings
from backend.embeddings import embed_texts
from backend.store import get_document
from backend.vector_store import search


def retrieve_top_k(doc_id: str, query: str, top_k: int = 5) -> List[Dict]:
    session = get_document(doc_id)
    query_embedding = embed_texts([query])[0]
    scores, indices = search(session.index, query_embedding, top_k)
    results = []
    for score, idx in zip(scores, indices):
        if idx == -1:
            continue
        results.append(
            {
                "chunk_id": int(idx),
                "text": session.chunks[idx],
                "page": session.chunk_pages[idx],
                "score": float(score),
            }
        )
    return results


def get_document_context(doc_id: str, max_chars: int = None) -> str:
    if max_chars is None:
        max_chars = settings.MAX_CONTEXT_CHARS
    session = get_document(doc_id)

    if len(session.cleaned_text) <= max_chars:
        return session.cleaned_text

    chunks = session.chunks
    avg_len = sum(len(c) for c in chunks) / len(chunks)
    target_count = max(1, int(max_chars / avg_len))
    positions = np.linspace(0, len(chunks) - 1, num=min(target_count, len(chunks)))
    indices = sorted(set(int(i) for i in positions))
    return "\n\n".join(chunks[i] for i in indices)[:max_chars]
