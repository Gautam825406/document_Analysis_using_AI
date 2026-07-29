import json
import re
from typing import Dict, List

from groq import Groq

from backend.config import settings


class GroqAPIError(Exception):
    pass


_client = None


def get_client() -> Groq:
    global _client
    if _client is None:
        if not settings.GROQ_API_KEY:
            raise GroqAPIError("GROQ_API_KEY is not configured. Set it in your .env file.")
        _client = Groq(api_key=settings.GROQ_API_KEY)
    return _client


def _chat(
    messages: List[Dict[str, str]],
    temperature: float = 0.3,
    json_mode: bool = False,
    max_tokens: int = 1024,
) -> str:
    kwargs = {"response_format": {"type": "json_object"}} if json_mode else {}
    try:
        response = get_client().chat.completions.create(
            model=settings.GROQ_MODEL,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=30,
            **kwargs,
        )
    except Exception as e:
        raise GroqAPIError(str(e)) from e
    return response.choices[0].message.content


def _safe_json_parse(raw: str) -> dict:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if match:
            return json.loads(match.group(0))
        raise GroqAPIError("Failed to parse LLM JSON response")


def generate_answer(question: str, chunks: List[Dict]) -> str:
    context = "\n\n".join(f"[Page {c['page']}] {c['text']}" for c in chunks)
    messages = [
        {
            "role": "system",
            "content": (
                "You are a document Q&A assistant. Answer the user's question using ONLY the "
                "provided context excerpts. Cite the page number(s) you used, e.g. (Page 3). "
                "If the answer cannot be found in the context, say clearly that the document "
                "does not contain the answer. Do not use outside knowledge."
            ),
        },
        {
            "role": "user",
            "content": f"Context:\n{context}\n\nQuestion: {question}",
        },
    ]
    return _chat(messages, temperature=0.2, max_tokens=600)


def generate_summary(context: str) -> str:
    messages = [
        {
            "role": "system",
            "content": (
                "You are a document summarization assistant. Write a clear, well-organized "
                "summary of the provided document text, covering its main points and structure."
            ),
        },
        {"role": "user", "content": f"Document text:\n{context}"},
    ]
    return _chat(messages, temperature=0.3, max_tokens=800)


def generate_keywords(context: str, max_keywords: int = 15) -> List[str]:
    messages = [
        {
            "role": "system",
            "content": (
                f"Extract up to {max_keywords} of the most important keywords or key phrases "
                'from the document text. Respond with strict JSON: {"keywords": ["...", ...]}.'
            ),
        },
        {"role": "user", "content": f"Document text:\n{context}"},
    ]
    raw = _chat(messages, temperature=0.2, json_mode=True, max_tokens=500)
    data = _safe_json_parse(raw)
    return data.get("keywords", [])


def generate_faqs(context: str, num_faqs: int = 5) -> List[Dict[str, str]]:
    messages = [
        {
            "role": "system",
            "content": (
                f"Generate {num_faqs} frequently asked questions and their answers based on "
                'the document text. Respond with strict JSON: {"faqs": [{"question": "...", '
                '"answer": "..."}, ...]}.'
            ),
        },
        {"role": "user", "content": f"Document text:\n{context}"},
    ]
    raw = _chat(messages, temperature=0.4, json_mode=True, max_tokens=1200)
    data = _safe_json_parse(raw)
    return data.get("faqs", [])


def generate_entities(context: str) -> List[Dict[str, str]]:
    messages = [
        {
            "role": "system",
            "content": (
                "Extract named entities from the document text. Classify each entity into one "
                "of: PERSON, ORGANIZATION, LOCATION, DATE, MISC. Respond with strict JSON: "
                '{"entities": [{"text": "...", "type": "..."}, ...]}. Avoid duplicates.'
            ),
        },
        {"role": "user", "content": f"Document text:\n{context}"},
    ]
    raw = _chat(messages, temperature=0.1, json_mode=True, max_tokens=1200)
    data = _safe_json_parse(raw)
    return data.get("entities", [])
