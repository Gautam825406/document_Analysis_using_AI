import time
import uuid

from fastapi import APIRouter, File, HTTPException, UploadFile

from backend.chunking import build_chunks_with_pages
from backend.config import settings
from backend.embeddings import embed_texts
from backend.openai_client import (
    OpenAIAPIError,
    generate_answer,
    generate_entities,
    generate_faqs,
    generate_keywords,
    generate_summary,
)
from backend.pdf_utils import MIN_EXTRACTABLE_CHARS, process_pdf
from backend.retriever import get_document_context, retrieve_top_k
from backend.schemas import (
    AskRequest,
    AskResponse,
    EntitiesRequest,
    EntitiesResponse,
    FaqsRequest,
    FaqsResponse,
    HealthResponse,
    KeywordsRequest,
    KeywordsResponse,
    SourceChunk,
    SummaryRequest,
    SummaryResponse,
    UploadResponse,
)
from backend.store import DocumentSession, get_document, save_document
from backend.vector_store import build_index

router = APIRouter(prefix="/api")


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(
        status="ok", openai_key_configured=settings.openai_key_configured
    )


@router.post("/upload", response_model=UploadResponse)
def upload(file: UploadFile = File(...)) -> UploadResponse:
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")

    file_bytes = file.file.read()
    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    if len(file_bytes) > max_bytes:
        raise HTTPException(
            status_code=400,
            detail=f"File exceeds the {settings.MAX_UPLOAD_MB}MB upload limit.",
        )

    try:
        pages, full_text = process_pdf(file_bytes)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    if len(full_text.strip()) < MIN_EXTRACTABLE_CHARS:
        raise HTTPException(
            status_code=422,
            detail=(
                "Could not extract readable text from this PDF. It may be a scanned/"
                "image-only document, which is not supported."
            ),
        )

    try:
        chunks, chunk_pages = build_chunks_with_pages(
            pages, settings.CHUNK_SIZE, settings.CHUNK_OVERLAP
        )
        embeddings = embed_texts(chunks)
        index = build_index(embeddings)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to process document: {e}") from e

    doc_id = uuid.uuid4().hex
    session = DocumentSession(
        doc_id=doc_id,
        filename=file.filename,
        cleaned_text=full_text,
        pages=pages,
        chunks=chunks,
        chunk_pages=chunk_pages,
        embeddings=embeddings,
        index=index,
        created_at=time.time(),
    )
    save_document(session)

    return UploadResponse(
        doc_id=doc_id,
        filename=file.filename,
        num_pages=len(pages),
        num_chunks=len(chunks),
        char_count=len(full_text),
    )


@router.post("/ask", response_model=AskResponse)
def ask(request: AskRequest) -> AskResponse:
    if not request.question.strip():
        raise HTTPException(status_code=400, detail="Question must not be empty.")
    get_document(request.doc_id)
    chunks = retrieve_top_k(request.doc_id, request.question, request.top_k)
    try:
        answer = generate_answer(request.question, chunks)
    except OpenAIAPIError as e:
        raise HTTPException(status_code=502, detail=f"LLM service error: {e}") from e
    sources = [SourceChunk(**c) for c in chunks]
    return AskResponse(answer=answer, sources=sources)


@router.post("/summary", response_model=SummaryResponse)
def summary(request: SummaryRequest) -> SummaryResponse:
    context = get_document_context(request.doc_id)
    try:
        text = generate_summary(context)
    except OpenAIAPIError as e:
        raise HTTPException(status_code=502, detail=f"LLM service error: {e}") from e
    return SummaryResponse(summary=text)


@router.post("/keywords", response_model=KeywordsResponse)
def keywords(request: KeywordsRequest) -> KeywordsResponse:
    context = get_document_context(request.doc_id)
    try:
        kw = generate_keywords(context, request.max_keywords)
    except OpenAIAPIError as e:
        raise HTTPException(status_code=502, detail=f"LLM service error: {e}") from e
    return KeywordsResponse(keywords=kw)


@router.post("/faqs", response_model=FaqsResponse)
def faqs(request: FaqsRequest) -> FaqsResponse:
    context = get_document_context(request.doc_id)
    try:
        items = generate_faqs(context, request.num_faqs)
    except OpenAIAPIError as e:
        raise HTTPException(status_code=502, detail=f"LLM service error: {e}") from e
    return FaqsResponse(faqs=items)


@router.post("/entities", response_model=EntitiesResponse)
def entities(request: EntitiesRequest) -> EntitiesResponse:
    context = get_document_context(request.doc_id)
    try:
        items = generate_entities(context)
    except OpenAIAPIError as e:
        raise HTTPException(status_code=502, detail=f"LLM service error: {e}") from e
    return EntitiesResponse(entities=items)
