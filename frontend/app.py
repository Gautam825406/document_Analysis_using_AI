import os

import requests
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")

st.set_page_config(page_title="PDF Document Analysis", layout="wide")


def api_post(path: str, json: dict = None, files: dict = None):
    try:
        resp = requests.post(f"{BACKEND_URL}{path}", json=json, files=files, timeout=60)
    except requests.exceptions.RequestException:
        st.error(f"Cannot reach backend. Is uvicorn running on {BACKEND_URL}?")
        return None

    if resp.status_code == 404:
        st.session_state.doc_id = None
        st.error("Session expired or document not found. Please re-upload the PDF.")
        return None

    if resp.status_code >= 400:
        try:
            detail = resp.json().get("detail", resp.text)
        except ValueError:
            detail = resp.text
        st.error(detail)
        return None

    return resp.json()


def reset_results():
    for key in ("summary", "keywords", "faqs", "entities", "chat_history"):
        st.session_state.pop(key, None)


if "doc_id" not in st.session_state:
    st.session_state.doc_id = None

st.title("PDF Document Analysis")

with st.sidebar:
    st.header("Upload a Document")
    uploaded_file = st.file_uploader("Choose a PDF", type=["pdf"])
    if st.button("Process Document", disabled=uploaded_file is None):
        with st.spinner("Extracting, chunking, and indexing the document..."):
            files = {"file": (uploaded_file.name, uploaded_file.getvalue(), "application/pdf")}
            result = api_post("/api/upload", files=files)
        if result:
            st.session_state.doc_id = result["doc_id"]
            st.session_state.filename = result["filename"]
            st.session_state.num_pages = result["num_pages"]
            st.session_state.num_chunks = result["num_chunks"]
            reset_results()
            st.success(
                f"Processed '{result['filename']}': "
                f"{result['num_pages']} pages, {result['num_chunks']} chunks."
            )

    if st.session_state.doc_id:
        st.markdown("---")
        st.caption(f"Loaded: **{st.session_state.filename}**")
        st.caption(f"{st.session_state.num_pages} pages · {st.session_state.num_chunks} chunks")

if not st.session_state.doc_id:
    st.info("Upload and process a PDF from the sidebar to get started.")
    st.stop()

doc_id = st.session_state.doc_id
tabs = st.tabs(["Summary", "Q&A", "Keywords", "FAQs", "Entities"])

with tabs[0]:
    if st.button("Generate Summary"):
        with st.spinner("Summarizing..."):
            result = api_post("/api/summary", json={"doc_id": doc_id})
        if result:
            st.session_state.summary = result["summary"]
    if "summary" in st.session_state:
        st.markdown(st.session_state.summary)

with tabs[1]:
    st.session_state.setdefault("chat_history", [])
    question = st.text_input("Ask a question about the document")
    if st.button("Ask") and question.strip():
        with st.spinner("Thinking..."):
            result = api_post("/api/ask", json={"doc_id": doc_id, "question": question})
        if result:
            st.session_state.chat_history.append(
                {"question": question, "answer": result["answer"], "sources": result["sources"]}
            )
    for turn in reversed(st.session_state.chat_history):
        st.markdown(f"**Q: {turn['question']}**")
        st.markdown(turn["answer"])
        with st.expander("Sources"):
            for src in turn["sources"]:
                st.markdown(f"**Page {src['page']}** (score: {src['score']:.2f})")
                st.caption(src["text"])
        st.markdown("---")

with tabs[2]:
    if st.button("Extract Keywords"):
        with st.spinner("Extracting keywords..."):
            result = api_post("/api/keywords", json={"doc_id": doc_id})
        if result:
            st.session_state.keywords = result["keywords"]
    if "keywords" in st.session_state:
        st.write(", ".join(st.session_state.keywords))

with tabs[3]:
    if st.button("Generate FAQs"):
        with st.spinner("Generating FAQs..."):
            result = api_post("/api/faqs", json={"doc_id": doc_id})
        if result:
            st.session_state.faqs = result["faqs"]
    if "faqs" in st.session_state:
        for item in st.session_state.faqs:
            with st.expander(item["question"]):
                st.markdown(item["answer"])

with tabs[4]:
    if st.button("Extract Entities"):
        with st.spinner("Extracting entities..."):
            result = api_post("/api/entities", json={"doc_id": doc_id})
        if result:
            st.session_state.entities = result["entities"]
    if "entities" in st.session_state:
        grouped = {}
        for ent in st.session_state.entities:
            grouped.setdefault(ent["type"], []).append(ent["text"])
        for ent_type, items in grouped.items():
            st.markdown(f"**{ent_type}**")
            st.write(", ".join(items))
