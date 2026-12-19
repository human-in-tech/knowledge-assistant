import os

import httpx
import streamlit as st

st.set_page_config(page_title="Knowledge Assistant", page_icon="📚", layout="wide")
st.markdown(
    """
    <style>
    :root { color-scheme: light dark; }
    [data-testid="stAppViewContainer"] {
        background: light-dark(#f7f7f2, #171b18);
    }
    [data-testid="stSidebar"] {
        background: light-dark(#edf0e9, #202720);
        border-right: 1px solid light-dark(#d9ded5, #394139);
    }
    [data-testid="stHeader"] { background: transparent; }
    .block-container { max-width: 1240px; padding-top: 2rem; padding-bottom: 3rem; }
    .eyebrow {
        color: light-dark(#526b55, #b2cdb3);
        font-size: .75rem;
        font-weight: 700;
        letter-spacing: .12em;
        text-transform: uppercase;
        margin-bottom: .5rem;
    }
    .hero-copy {
        color: light-dark(#4b574e, #c4cec5);
        font-size: 1.08rem;
        max-width: 68rem;
        line-height: 1.65;
    }
    .topic-chip {
        display: inline-block;
        border: 1px solid light-dark(#d3ddce, #455448);
        border-radius: 999px;
        color: light-dark(#3e5b43, #c1d8c2);
        padding: .35rem .7rem;
        margin: .2rem .25rem .2rem 0;
        font-size: .86rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

DEMO_SUMMARY = (
    "Explore a fictional comic publisher's day-to-day work: editorial approvals, "
    "submissions and script revisions, rights clearance, production handoffs, "
    "release planning, and marketing embargoes. The company, people, titles, and "
    "policies in this corpus are synthetic."
)
DEMO_TOPICS = (
    "Editorial governance",
    "Submission intake",
    "Rights and licensing",
    "Production",
    "Release planning",
    "Marketing embargoes",
)
SUGGESTED_QUESTIONS = (
    "Who issues the final written editorial greenlight?",
    "On what date does Meridian Circuit #12 go on sale?",
    "What must a team submit before pitching an adaptation externally?",
    "What approvals are needed to add a third-party logo after script lock?",
)


def api_request(api_url: str, method: str, path: str, timeout: float = 10, **kwargs):
    try:
        return httpx.request(
            method,
            f"{api_url.rstrip('/')}{path}",
            timeout=timeout,
            **kwargs,
        )
    except httpx.RequestError:
        return None


def error_detail(response: httpx.Response) -> str:
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        detail = None
    return str(detail or "The request could not be completed.")


def request_error(response: httpx.Response | None, action: str) -> str:
    if response is None:
        return "The API is not reachable. Check the API URL and server status."
    return f"{action}: {error_detail(response)}"


def render_citations(citations: list[dict]) -> None:
    for index, source in enumerate(citations, start=1):
        page = f" · page {source['page_number']}" if source.get("page_number") else ""
        with st.expander(f"{index}. {source['document_name']}{page}"):
            st.write(source["content"])


def load_capabilities(api_url: str) -> dict | None:
    response = api_request(api_url, "GET", "/capabilities")
    if response is None:
        st.error("The API is not reachable. Check the API URL and server status.")
        return None
    if not response.is_success:
        st.error(f"Could not read API capabilities: {error_detail(response)}")
        return None
    capabilities = response.json()
    if capabilities.get("app_mode") not in {"local", "demo"}:
        st.error("The API returned an unknown application mode.")
        return None
    return capabilities


if "messages" not in st.session_state:
    st.session_state.messages = []

notification = st.session_state.pop("notification", None)
notification_kind = st.session_state.pop("notification_kind", "success")
if notification:
    if notification_kind == "warning":
        st.warning(notification)
    else:
        st.success(notification)

default_api_url = os.environ.get("API_URL", "http://localhost:8000")
mode_hint = os.environ.get("APP_MODE", "local").strip().lower()
api_url = (
    default_api_url
    if mode_hint == "demo"
    else st.session_state.get("api_url", default_api_url)
)
capabilities = load_capabilities(api_url)
if capabilities is None:
    st.title("Knowledge Assistant")
    st.sidebar.text_input("API URL", value=api_url, key="api_url")
    st.stop()

app_mode = capabilities["app_mode"]
can_manage_documents = bool(capabilities.get("can_manage_documents"))
if app_mode == "local":
    api_url = st.sidebar.text_input("API URL", value=api_url, key="api_url")
    if api_url.rstrip("/") != st.session_state.get("loaded_api_url", default_api_url).rstrip("/"):
        capabilities = load_capabilities(api_url)
        if capabilities is None:
            st.title("Knowledge Assistant")
            st.stop()
        app_mode = capabilities["app_mode"]
        can_manage_documents = bool(capabilities.get("can_manage_documents"))
    st.session_state.loaded_api_url = api_url

documents_response = api_request(api_url, "GET", "/documents")
if documents_response is None:
    st.error("The API is not reachable. Check the API URL and server status.")
    st.stop()
if not documents_response.is_success:
    st.error(f"Could not load the corpus: {error_detail(documents_response)}")
    st.stop()
documents = documents_response.json()

st.title("Knowledge Assistant")
if app_mode == "demo":
    st.markdown('<p class="eyebrow">Public read-only demo</p>', unsafe_allow_html=True)
    st.markdown("## Get to know the synthetic corpus")
    st.markdown(f'<p class="hero-copy">{DEMO_SUMMARY}</p>', unsafe_allow_html=True)
    overview_col, topics_col = st.columns([1.25, 1])
    with overview_col:
        st.metric("Documents in this corpus", len(documents))
        st.caption("All documents are synthetic examples. Nothing here is a real company record.")
    with topics_col:
        st.markdown("**Topics covered**")
        topics_html = "".join(
            f'<span class="topic-chip">{topic}</span>' for topic in DEMO_TOPICS
        )
        st.markdown(topics_html, unsafe_allow_html=True)

    st.markdown("### Try a question")
    question_columns = st.columns(2)
    for index, suggested_question in enumerate(SUGGESTED_QUESTIONS):
        with question_columns[index % 2]:
            if st.button(
                suggested_question,
                key=f"suggested-question-{index}",
                use_container_width=True,
            ):
                st.session_state.pending_question = suggested_question

    st.markdown("### Browse the corpus")
    if documents:
        selected_document = st.selectbox(
            "Choose a synthetic source document",
            documents,
            format_func=lambda document: document["filename"],
        )
        detail_response = api_request(
            api_url,
            "GET",
            f"/documents/{selected_document['id']}",
        )
        if detail_response and detail_response.is_success:
            chunks = detail_response.json().get("chunks", [])
            with st.expander("Read sample excerpts", expanded=False):
                if not chunks:
                    st.info("This document has no indexed text excerpts yet.")
                for chunk in chunks[:3]:
                    st.write(chunk["content"])
                    st.divider()
        else:
            st.error(request_error(detail_response, "Could not open this document"))
    else:
        st.info("The demo corpus is being prepared. Please try again later.")
else:
    st.markdown('<p class="eyebrow">Local workspace</p>', unsafe_allow_html=True)
    st.markdown("Ask questions across your indexed documents and inspect their citations.")
    st.caption("Try asking about an owner, deadline, policy rule, or comparing two documents.")

    with st.sidebar:
        st.divider()
        st.subheader("Corpus")
        st.metric("Indexed documents", len(documents))
        if not documents:
            st.caption("Upload a file or import a folder to start building your corpus.")
        for document in documents:
            with st.expander(
                f"{document['filename']} · {document['status']}",
                expanded=False,
            ):
                st.caption(f"{document['chunk_count']} indexed excerpts")
                if can_manage_documents:
                    reindex_col, delete_col = st.columns(2)
                    if reindex_col.button("Re-index", key=f"reindex-{document['id']}"):
                        with st.spinner(f"Re-indexing {document['filename']}..."):
                            response = api_request(
                                api_url,
                                "POST",
                                f"/documents/{document['id']}/reindex",
                                timeout=120,
                            )
                        if response and response.is_success:
                            st.session_state.notification = f"Re-indexed {document['filename']}"
                            st.rerun()
                        else:
                            st.error(request_error(response, "Could not re-index this document"))
                    if delete_col.button("Delete", key=f"delete-{document['id']}"):
                        response = api_request(
                            api_url,
                            "DELETE",
                            f"/documents/{document['id']}",
                        )
                        if response and response.is_success:
                            result = response.json()
                            if result["cleanup_pending"]:
                                st.session_state.notification = (
                                    f"Deleted {document['filename']}; source-file cleanup is pending."
                                )
                                st.session_state.notification_kind = "warning"
                            else:
                                st.session_state.notification = f"Deleted {document['filename']}"
                            st.rerun()
                        else:
                            st.error(request_error(response, "Could not delete this document"))

        st.divider()
        if can_manage_documents:
            with st.expander("Add to the local corpus", expanded=not documents):
                uploaded = st.file_uploader("PDF, DOCX, TXT, or Markdown")
                if uploaded and st.button("Upload and index", key="upload-document"):
                    with st.spinner("Uploading and indexing document..."):
                        response = api_request(
                            api_url,
                            "POST",
                            "/documents/upload",
                            timeout=120,
                            files={"file": (uploaded.name, uploaded.getvalue())},
                        )
                    if response and response.is_success:
                        result = response.json()
                        st.session_state.notification = (
                            f"Indexed {result['filename']}"
                            if result["created"]
                            else f"{result['filename']} was already indexed."
                        )
                        st.rerun()
                    else:
                        st.error(request_error(response, "Could not upload this document"))

                url = st.text_input("Or index one webpage URL")
                if url and st.button("Index webpage", key="index-webpage"):
                    with st.spinner("Fetching and indexing webpage..."):
                        response = api_request(
                            api_url,
                            "POST",
                            "/documents/ingest",
                            timeout=120,
                            json={"url": url},
                        )
                    if response and response.is_success:
                        result = response.json()
                        st.session_state.notification = (
                            f"Indexed {result['filename']}"
                            if result["created"]
                            else f"{result['filename']} was already indexed."
                        )
                        st.rerun()
                    else:
                        st.error(request_error(response, "Could not index this webpage"))
        else:
            st.caption("Corpus management is disabled by the API configuration.")

pending_question = st.session_state.pop("pending_question", None)
typed_question = st.chat_input("Ask a question about this corpus")
question = pending_question or typed_question
if question:
    st.session_state.messages.append({"role": "user", "content": question})
    with st.spinner("Searching the corpus and preparing a cited answer..."):
        response = api_request(
            api_url,
            "POST",
            "/query",
            timeout=120,
            json={"query": question},
        )
    if response and response.is_success:
        answer = response.json()
        st.session_state.messages.append(
            {
                "role": "assistant",
                "content": answer["answer"],
                "citations": answer.get("citations", []),
            }
        )
    elif response:
        st.session_state.messages.append(
            {
                "role": "assistant",
                "content": request_error(response, "The query failed"),
                "citations": [],
            }
        )
    else:
        st.session_state.messages.append(
            {
                "role": "assistant",
                "content": request_error(response, "The query failed"),
                "citations": [],
            }
        )

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        if message.get("citations"):
            render_citations(message["citations"])
