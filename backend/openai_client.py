import json
import re
from typing import Dict, List

from openai import OpenAI, OpenAIError

from backend.config import settings


class OpenAIAPIError(Exception):
    pass


_client = None


def get_client() -> OpenAI:
    global _client
    if _client is None:
        if not settings.openai_key_configured:
            raise OpenAIAPIError(
                "OPENAI_API_KEY is not configured. Set it in your .env file."
            )
        _client = OpenAI(api_key=settings.OPENAI_API_KEY, timeout=60.0)
    return _client


def _chat(
    messages: List[Dict[str, str]],
    json_mode: bool = False,
    max_tokens: int = 1024,
) -> str:
    instructions = "\n\n".join(
        message["content"] for message in messages if message["role"] == "system"
    )
    user_input = "\n\n".join(
        message["content"] for message in messages if message["role"] == "user"
    )
    if json_mode:
        instructions += "\nReturn only a valid JSON object without Markdown fences."
    def create_response(output_tokens: int):
        return get_client().responses.create(
            model=settings.OPENAI_MODEL,
            instructions=instructions,
            input=user_input,
            reasoning={"effort": "minimal"},
            max_output_tokens=output_tokens,
        )

    try:
        response = create_response(max_tokens)
        if (
            not response.output_text
            and response.status == "incomplete"
            and response.incomplete_details
            and response.incomplete_details.reason == "max_output_tokens"
        ):
            response = create_response(max_tokens * 2)
    except OpenAIError as e:
        raise OpenAIAPIError(str(e)) from e
    if not response.output_text:
        detail = (
            f" Response status: {response.status}."
            if response.status
            else ""
        )
        raise OpenAIAPIError(f"OpenAI returned an empty response.{detail}")
    return response.output_text


def _safe_json_parse(raw: str) -> dict:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if match:
            return json.loads(match.group(0))
        raise OpenAIAPIError("Failed to parse LLM JSON response")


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
    return _chat(messages, max_tokens=1000)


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
    return _chat(messages, max_tokens=1600)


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
    raw = _chat(messages, json_mode=True, max_tokens=800)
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
    raw = _chat(messages, json_mode=True, max_tokens=2000)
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
    raw = _chat(messages, json_mode=True, max_tokens=2000)
    data = _safe_json_parse(raw)
    return data.get("entities", [])
