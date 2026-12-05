import httpx
import streamlit as st

st.set_page_config(page_title="Knowledge Assistant", page_icon="📚")
st.title("Knowledge Assistant")
notification = st.session_state.pop("notification", None)
if notification:
    st.success(notification)
api_url = st.sidebar.text_input("API URL", "http://localhost:8000")


def api_request(
    method: str, path: str, timeout: float = 10, **kwargs
) -> httpx.Response | None:
    try:
        return httpx.request(method, f"{api_url.rstrip('/')}{path}", timeout=timeout, **kwargs)
    except httpx.RequestError:
        st.error("The API is not reachable. Check the API URL and server status.")
        return None


with st.expander("Add a document", expanded=True):
    uploaded = st.file_uploader("PDF, DOCX, TXT, or Markdown")
    if uploaded and st.button("Upload and index"):
        with st.spinner("Uploading and indexing document..."):
            response = api_request(
                "POST",
                "/documents/upload",
                timeout=120,
                files={"file": (uploaded.name, uploaded.getvalue())},
            )
        if response and response.is_success:
            st.success(f"Indexed {response.json()['filename']}")
        elif response:
            st.error(response.text)
    url = st.text_input("Or index one webpage URL")
    if url and st.button("Index webpage"):
        with st.spinner("Fetching and indexing webpage..."):
            response = api_request(
                "POST", "/documents/ingest", timeout=120, json={"url": url}
            )
        if response and response.is_success:
            st.success(f"Indexed {response.json()['filename']}")
        elif response:
            st.error(response.text)

question = st.chat_input("Ask a question about indexed documents")
if question:
    with st.spinner("Searching documents and drafting a grounded answer..."):
        response = api_request("POST", "/query", timeout=120, json={"query": question})
    if response and response.is_success:
        data = response.json()
        st.markdown(data["answer"])
        for source in data["citations"]:
            page = f", page {source['page_number']}" if source.get("page_number") else ""
            with st.expander(f"{source['document_name']}{page} · score {source['score']}"):
                st.write(source["content"])
    elif response:
        st.error(response.text)

st.subheader("Indexed documents")
response = api_request("GET", "/documents")
if response and response.is_success:
    documents = response.json()
    for doc in documents:
        c1, c2, c3 = st.columns([5, 1, 1])
        c1.write(f"**{doc['filename']}** · {doc['chunk_count']} chunks · {doc['status']}")
        if c2.button("Re-index", key=f"reindex-{doc['id']}"):
            with st.spinner(f"Re-indexing {doc['filename']}..."):
                reindex_response = api_request(
                    "POST", f"/documents/{doc['id']}/reindex", timeout=120
                )
            if reindex_response and reindex_response.is_success:
                st.session_state["notification"] = f"Re-indexed {doc['filename']}"
                st.rerun()
            elif reindex_response:
                st.error(reindex_response.text)
        if c3.button("Delete", key=f"delete-{doc['id']}"):
            delete_response = api_request("DELETE", f"/documents/{doc['id']}")
            if delete_response and delete_response.is_success:
                st.rerun()
            elif delete_response:
                st.error(delete_response.text)
