import re
import unicodedata
from collections import Counter
from typing import List, Tuple

import fitz

_PAGE_NUM_RE = re.compile(r"(?im)^\s*(page\s+)?\d{1,4}(\s+of\s+\d+)?\s*$")
_DASH_PAGE_NUM_RE = re.compile(r"(?im)^\s*-\s*\d+\s*-\s*$")
_MULTI_SPACE_RE = re.compile(r"[ \t]+")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")

MIN_EXTRACTABLE_CHARS = 30


def extract_pages(file_bytes: bytes) -> List[str]:
    try:
        doc = fitz.open(stream=file_bytes, filetype="pdf")
    except Exception as e:
        raise ValueError(f"Could not read PDF: {e}") from e
    try:
        pages = [page.get_text("text") for page in doc]
    finally:
        doc.close()
    return pages


def clean_page_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = _PAGE_NUM_RE.sub("", text)
    text = _DASH_PAGE_NUM_RE.sub("", text)
    text = _MULTI_SPACE_RE.sub(" ", text)
    text = _MULTI_NEWLINE_RE.sub("\n\n", text)
    return text.strip()


def detect_repeated_lines(pages: List[str], min_ratio: float = 0.6) -> set:
    counts: Counter = Counter()
    for p in pages:
        for line in {l.strip() for l in p.splitlines() if l.strip()}:
            counts[line] += 1
    n = len(pages)
    if n <= 1:
        return set()
    return {line for line, c in counts.items() if c / n >= min_ratio and len(line) < 100}


def process_pdf(file_bytes: bytes) -> Tuple[List[str], str]:
    raw_pages = extract_pages(file_bytes)
    cleaned = [clean_page_text(p) for p in raw_pages]
    repeated = detect_repeated_lines(cleaned)
    if repeated:
        cleaned = [
            "\n".join(line for line in p.splitlines() if line.strip() not in repeated)
            for p in cleaned
        ]
    full_text = "\n\n".join(p for p in cleaned if p)
    return cleaned, full_text
