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
    text_file.write_bytes(b"alpha\r\nbeta")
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


class FakeWebResponse:
    def __init__(self, body, headers=None):
        self.body = body
        self.iterated = False
        self.headers = {
            "content-type": "text/html; charset=utf-8",
            **(headers or {}),
        }
        self.encoding = "utf-8"

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def raise_for_status(self):
        return None

    def iter_raw(self, chunk_size):
        self.iterated = True
        for index in range(0, len(self.body), chunk_size):
            yield self.body[index : index + chunk_size]


class FakeWebClient:
    def __init__(self, response, calls, options):
        self.response = response
        self.calls = calls
        self.options = options

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def send(self, request, stream):
        self.calls.append((request, stream, self.options))
        return self.response


def install_web_client(monkeypatch, response):
    calls = []

    def client_factory(**options):
        return FakeWebClient(response, calls, options)

    monkeypatch.setattr("app.ingestion.loaders.httpx.Client", client_factory)
    return calls


def public_dns(*args, **kwargs):
    return [(None, None, None, None, ("93.184.216.34", 443))]


def test_extract_webpage_pins_public_host_and_does_not_follow_redirects(monkeypatch):
    monkeypatch.setattr(
        "app.ingestion.loaders.socket.getaddrinfo", public_dns
    )
    html = b"<html><title>Example</title><nav>ignore</nav><main>Useful evidence</main></html>"
    calls = install_web_client(monkeypatch, FakeWebResponse(html))

    result = extract_webpage("https://example.test/page")

    assert result.filename == "Example"
    assert "Useful evidence" in result.text
    assert "ignore" not in result.text
    request, stream, options = calls[0]
    assert request.url.host == "93.184.216.34"
    assert request.headers["host"] == "example.test"
    assert request.extensions["sni_hostname"] == "example.test"
    assert stream is True
    assert options["follow_redirects"] is False
    assert options["trust_env"] is False


def test_extract_webpage_pins_a_public_ipv6_address(monkeypatch):
    monkeypatch.setattr(
        "app.ingestion.loaders.socket.getaddrinfo",
        lambda *args, **kwargs: [(None, None, None, None, ("2606:4700:4700::1111", 443, 0, 0))],
    )
    calls = install_web_client(monkeypatch, FakeWebResponse(b"<main>IPv6 evidence</main>"))

    result = extract_webpage("https://example.test/ipv6")

    assert "IPv6 evidence" in result.text
    assert calls[0][0].url.host == "2606:4700:4700::1111"


def test_extract_webpage_rejects_private_addresses_before_request(monkeypatch):
    def private_address(*args, **kwargs):
        return [(None, None, None, None, ("127.0.0.1", 80))]

    monkeypatch.setattr("app.ingestion.loaders.socket.getaddrinfo", private_address)
    monkeypatch.setattr("app.ingestion.loaders.httpx.Client", lambda **kwargs: pytest.fail())

    with pytest.raises(ValueError, match="public address"):
        extract_webpage("http://example.test/private")


@pytest.mark.parametrize("addresses", [["93.184.216.34", "10.0.0.4"], ["::1"]])
def test_extract_webpage_rejects_mixed_or_ipv6_private_dns(monkeypatch, addresses):
    monkeypatch.setattr(
        "app.ingestion.loaders.socket.getaddrinfo",
        lambda *args, **kwargs: [
            (None, None, None, None, (address, 443)) for address in addresses
        ],
    )
    monkeypatch.setattr("app.ingestion.loaders.httpx.Client", lambda **kwargs: pytest.fail())

    with pytest.raises(ValueError, match="public"):
        extract_webpage("https://example.test/private")


def test_extract_webpage_rejects_oversized_stream_and_declared_length(monkeypatch):
    monkeypatch.setattr("app.ingestion.loaders.socket.getaddrinfo", public_dns)
    calls = install_web_client(monkeypatch, FakeWebResponse(b"123456"))

    with pytest.raises(ValueError, match="size limit"):
        extract_webpage("https://example.test/large", max_bytes=5)
    assert calls[0][1] is True

    response = FakeWebResponse(b"", headers={"content-length": "6"})
    calls = install_web_client(monkeypatch, response)
    with pytest.raises(ValueError, match="size limit"):
        extract_webpage("https://example.test/large", max_bytes=5)
    assert calls
    assert response.iterated is False


def test_extract_webpage_rejects_non_html_and_url_credentials(monkeypatch):
    monkeypatch.setattr("app.ingestion.loaders.socket.getaddrinfo", public_dns)
    calls = install_web_client(
        monkeypatch,
        FakeWebResponse(b"file", headers={"content-type": "application/pdf"}),
    )
    with pytest.raises(ValueError, match="HTML"):
        extract_webpage("https://example.test/file")
    assert calls

    with pytest.raises(ValueError, match="credentials"):
        extract_webpage("https://user:password@example.test/page")
    assert len(calls) == 1


def test_extract_webpage_rejects_compressed_body_without_reading_it(monkeypatch):
    monkeypatch.setattr("app.ingestion.loaders.socket.getaddrinfo", public_dns)
    calls = install_web_client(
        monkeypatch,
        FakeWebResponse(b"compressed", headers={"content-encoding": "gzip"}),
    )

    with pytest.raises(ValueError, match="Compressed"):
        extract_webpage("https://example.test/compressed")

    assert calls[0][1] is True


def test_extract_webpage_wraps_request_failures(monkeypatch):
    monkeypatch.setattr(
        "app.ingestion.loaders.socket.getaddrinfo",
        lambda *args, **kwargs: [(None, None, None, None, ("93.184.216.34", 80))],
    )
    class FailedClient:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def send(self, request, stream):
            raise httpx.ConnectError("offline")

    monkeypatch.setattr("app.ingestion.loaders.httpx.Client", lambda **kwargs: FailedClient())

    with pytest.raises(httpx.ConnectError):
        extract_webpage("http://example.test/offline")
