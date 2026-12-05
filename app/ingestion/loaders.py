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


def extract_webpage(url: str, timeout: float = 15.0) -> ExtractedDocument:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Website URL must use http or https")
    try:
        addresses = {
            item[4][0]
            for item in socket.getaddrinfo(
                parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80)
            )
        }
        if not addresses or any(
            not ipaddress.ip_address(address).is_global for address in addresses
        ):
            raise ValueError("Website URL must resolve to a public address")
    except socket.gaierror as exc:
        raise ValueError("Website hostname could not be resolved") from exc
    response = httpx.get(
        url,
        timeout=timeout,
        follow_redirects=False,
        headers={"User-Agent": "KnowledgeAssistant/0.1"},
    )
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    for node in soup(["script", "style", "nav", "footer", "header", "noscript"]):
        node.decompose()
    title = soup.title.string.strip() if soup.title and soup.title.string else url
    text = normalize_text(soup.get_text("\n", strip=True))
    if not text:
        raise ValueError("No readable text found at the webpage")
    return ExtractedDocument(text, title[:512], "web", url, [(None, text)])


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
