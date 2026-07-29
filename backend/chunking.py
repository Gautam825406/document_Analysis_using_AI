import bisect
import re
from typing import List, Tuple

_SENT_SPLIT_RE = re.compile(r'(?<=[.!?])\s+(?=[A-Z0-9"\'])')


def split_sentences(text: str) -> List[str]:
    return [s.strip() for s in _SENT_SPLIT_RE.split(text.replace("\n", " ")) if s.strip()]


def chunk_text(text: str, chunk_size: int = 1000, overlap: int = 150) -> List[str]:
    sentences = split_sentences(text)
    if not sentences:
        return []

    chunks: List[str] = []
    current: List[str] = []
    current_len = 0

    for sent in sentences:
        if current and current_len + len(sent) + 1 > chunk_size:
            chunks.append(" ".join(current))
            overlap_sents: List[str] = []
            overlap_len = 0
            for s in reversed(current):
                if overlap_len + len(s) > overlap:
                    break
                overlap_sents.insert(0, s)
                overlap_len += len(s)
            current, current_len = overlap_sents, overlap_len
        current.append(sent)
        current_len += len(sent) + 1

    if current:
        chunks.append(" ".join(current))

    if any(len(c) > chunk_size * 1.5 for c in chunks):
        hard_split: List[str] = []
        for c in chunks:
            for i in range(0, max(len(c), 1), chunk_size):
                hard_split.append(c[i : i + chunk_size])
        return hard_split

    return chunks


def build_chunks_with_pages(
    pages: List[str], chunk_size: int = 1000, overlap: int = 150
) -> Tuple[List[str], List[int]]:
    full_text = "\n\n".join(pages)

    offsets = []
    pos = 0
    for p in pages:
        offsets.append(pos)
        pos += len(p) + 2

    chunks = chunk_text(full_text, chunk_size, overlap)

    chunk_pages: List[int] = []
    search_from = 0
    for c in chunks:
        needle = c[:50]
        idx = full_text.find(needle, search_from)
        if idx == -1:
            idx = full_text.find(needle)
        idx = max(idx, 0)
        page_num = bisect.bisect_right(offsets, idx) - 1
        chunk_pages.append(max(page_num, 0) + 1)
        search_from = idx

    return chunks, chunk_pages
