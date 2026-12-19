import hashlib
import ipaddress
import re
import socket
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse
from zipfile import BadZipFile

import httpx
import pymupdf as fitz
from bs4 import BeautifulSoup
from docx import Document as DocxDocument
from docx.opc.exceptions import PackageNotFoundError

from app.core.config import get_settings


@dataclass
class ExtractedDocument:
    text: str
    filename: str
    source_type: str
    source_uri: str
    page_texts: list[tuple[int | None, str]]


def normalize_text(text: str) -> str:
    text = text.replace("\x00", " ").replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"[ \t]+", " ", text).strip()


def extract_file(path: Path, source_uri: str | None = None) -> ExtractedDocument:
    suffix = path.suffix.lower()
    try:
        if suffix == ".pdf":
            with fitz.open(path) as pdf:
                pages = [(i + 1, normalize_text(page.get_text())) for i, page in enumerate(pdf)]
            kind = "pdf"
        elif suffix == ".docx":
            doc = DocxDocument(path)
            text = "\n".join(p.text for p in doc.paragraphs if p.text.strip())
            pages, kind = [(None, normalize_text(text))], "docx"
        elif suffix in {".txt", ".md", ".markdown"}:
            text = normalize_text(path.read_text(encoding="utf-8", errors="replace"))
            pages, kind = [(None, text)], "markdown" if suffix != ".txt" else "text"
        else:
            raise ValueError(f"Unsupported file type: {suffix or '(none)'}")
    except ValueError:
        raise
    except (fitz.FileDataError, OSError, RuntimeError, BadZipFile, PackageNotFoundError):
        raise ValueError(f"Could not extract {suffix or 'unknown'} document") from None
    return ExtractedDocument(
        "\n\n".join(t for _, t in pages), path.name, kind, source_uri or str(path), pages
    )


def extract_webpage(
    url: str, timeout: float = 15.0, max_bytes: int | None = None
) -> ExtractedDocument:
    try:
        parsed = urlparse(url)
    except ValueError as exc:
        raise ValueError("Website URL is invalid") from exc
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Website URL must use http or https")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("Website URL must not contain credentials")
    try:
        port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
        original_url = httpx.URL(url)
    except (ValueError, httpx.InvalidURL) as exc:
        raise ValueError("Website URL is invalid") from exc

    host = original_url.host
    try:
        address_records = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError("Website hostname could not be resolved") from exc

    # Reject mixed public/private DNS responses. The checked address is also the
    # connection address below, preventing a second DNS lookup from rebinding.
    public_addresses: list[str] = []
    for record in address_records:
        address_text = record[4][0].split("%", 1)[0]
        try:
            address = ipaddress.ip_address(address_text)
        except ValueError as exc:
            raise ValueError("Website URL resolved to an invalid address") from exc
        if not address.is_global:
            raise ValueError("Website URL must resolve only to public addresses")
        normalized_address = address.compressed
        if normalized_address not in public_addresses:
            public_addresses.append(normalized_address)
    if not public_addresses:
        raise ValueError("Website URL must resolve to a public address")

    settings = get_settings()
    byte_limit = (
        max_bytes if max_bytes is not None else getattr(settings, "max_webpage_bytes", 5_000_000)
    )
    if byte_limit < 1:
        raise ValueError("Webpage byte limit must be positive")

    host_header = original_url.netloc.decode("ascii")
    request_extensions = {}
    try:
        ipaddress.ip_address(host)
        host_is_ip = True
    except ValueError:
        host_is_ip = False
    if original_url.scheme == "https" and not host_is_ip:
        # HTTPX forwards this httpcore extension to TLS, so certificate
        # verification/SNI still use the original hostname while TCP connects
        # to the already-vetted IP literal.
        request_extensions["sni_hostname"] = host

    pinned_url = original_url.copy_with(host=public_addresses[0])
    request = httpx.Request(
        "GET",
        pinned_url,
        headers={
            "Host": host_header,
            "User-Agent": "KnowledgeAssistant/0.1",
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Encoding": "identity",
        },
        extensions=request_extensions,
    )

    with httpx.Client(timeout=timeout, follow_redirects=False, trust_env=False) as client:
        with client.send(request, stream=True) as response:
            response.raise_for_status()
            content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if content_type not in {"text/html", "application/xhtml+xml"}:
                raise ValueError("Website response must be HTML")
            content_encoding = response.headers.get("content-encoding", "identity").strip().lower()
            if content_encoding not in {"", "identity"}:
                raise ValueError("Compressed webpage responses are not supported")
            declared_length = response.headers.get("content-length")
            if declared_length is not None:
                try:
                    if int(declared_length) < 0:
                        raise ValueError
                except ValueError as exc:
                    raise ValueError("Website response has an invalid content length") from exc
                if int(declared_length) > byte_limit:
                    raise ValueError("Website response exceeds the configured size limit")

            body = bytearray()
            for chunk in response.iter_raw(chunk_size=64 * 1024):
                if len(body) + len(chunk) > byte_limit:
                    raise ValueError("Website response exceeds the configured size limit")
                body.extend(chunk)
            try:
                html = body.decode(response.encoding or "utf-8", errors="replace")
            except LookupError:
                html = body.decode("utf-8", errors="replace")

    soup = BeautifulSoup(html, "html.parser")
    for node in soup(["script", "style", "nav", "footer", "header", "noscript"]):
        node.decompose()
    title = soup.title.string.strip() if soup.title and soup.title.string else url
    text = normalize_text(soup.get_text("\n", strip=True))
    if not text:
        raise ValueError("No readable text found at the webpage")
    return ExtractedDocument(text, title[:512], "web", url, [(None, text)])


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
