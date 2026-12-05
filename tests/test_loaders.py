from pathlib import Path

import httpx
import pymupdf
import pytest
from docx import Document as DocxDocument

from app.ingestion.loaders import (
    content_hash,
    extract_file,
    extract_webpage,
    normalize_text,
)


def test_normalize_text_and_hash():
    assert normalize_text(" a\t b\r\nc\x00 ") == "a b\nc"
    assert content_hash("same") == content_hash("same")
    assert content_hash("same") != content_hash("different")


def test_extract_text_and_markdown(tmp_path: Path):
    text_file = tmp_path / "notes.txt"
    markdown_file = tmp_path / "guide.md"
    text_file.write_text("alpha\r\nbeta", encoding="utf-8")
    markdown_file.write_text("# Title\n\nbody", encoding="utf-8")

    text_doc = extract_file(text_file)
    markdown_doc = extract_file(markdown_file)

    assert text_doc.text == "alpha\nbeta"
    assert text_doc.source_type == "text"
    assert markdown_doc.text == "# Title\n\nbody"
    assert markdown_doc.source_type == "markdown"


def test_extract_generated_pdf_and_docx(tmp_path: Path):
    pdf_path = tmp_path / "guide.pdf"
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "synthetic PDF evidence")
    pdf.save(pdf_path)
    pdf.close()

    docx_path = tmp_path / "guide.docx"
    word_doc = DocxDocument()
    word_doc.add_paragraph("synthetic DOCX evidence")
    word_doc.save(docx_path)

    pdf_result = extract_file(pdf_path)
    docx_result = extract_file(docx_path)

    assert "synthetic PDF evidence" in pdf_result.text
    assert pdf_result.page_texts[0][0] == 1
    assert docx_result.text == "synthetic DOCX evidence"
    assert docx_result.source_type == "docx"


@pytest.mark.parametrize("suffix", [".pdf", ".docx"])
def test_corrupt_documents_raise_a_validation_error(tmp_path: Path, suffix: str):
    path = tmp_path / f"broken{suffix}"
    path.write_bytes(b"not a valid document")

    with pytest.raises(ValueError, match="Could not extract"):
        extract_file(path)


def test_extract_webpage_uses_public_host_and_does_not_follow_redirects(monkeypatch):
    monkeypatch.setattr(
        "app.ingestion.loaders.socket.getaddrinfo",
        lambda *args, **kwargs: [(None, None, None, None, ("93.184.216.34", 80))],
    )
    calls = []

    class Response:
        text = "<html><title>Example</title><nav>ignore</nav><main>Useful evidence</main></html>"

        def raise_for_status(self):
            return None

    def fake_get(url, **kwargs):
        calls.append((url, kwargs))
        return Response()

    monkeypatch.setattr("app.ingestion.loaders.httpx.get", fake_get)

    result = extract_webpage("https://example.test/page")

    assert result.filename == "Example"
    assert "Useful evidence" in result.text
    assert "ignore" not in result.text
    assert calls[0][1]["follow_redirects"] is False


def test_extract_webpage_rejects_private_addresses_before_request(monkeypatch):
    def private_address(*args, **kwargs):
        return [(None, None, None, None, ("127.0.0.1", 80))]

    monkeypatch.setattr("app.ingestion.loaders.socket.getaddrinfo", private_address)
    monkeypatch.setattr(
        "app.ingestion.loaders.httpx.get",
        lambda *args, **kwargs: pytest.fail("private host must not be requested"),
    )

    with pytest.raises(ValueError, match="public address"):
        extract_webpage("http://example.test/private")


def test_extract_webpage_wraps_request_failures(monkeypatch):
    monkeypatch.setattr(
        "app.ingestion.loaders.socket.getaddrinfo",
        lambda *args, **kwargs: [(None, None, None, None, ("93.184.216.34", 80))],
    )
    monkeypatch.setattr(
        "app.ingestion.loaders.httpx.get",
        lambda *args, **kwargs: (_ for _ in ()).throw(httpx.ConnectError("offline")),
    )

    with pytest.raises(httpx.ConnectError):
        extract_webpage("http://example.test/offline")
