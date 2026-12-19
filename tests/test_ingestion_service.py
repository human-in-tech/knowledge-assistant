from io import BytesIO
import os
from pathlib import Path
from types import SimpleNamespace
import time

import pymupdf
import pytest
from docx import Document as DocxDocument

from app.ingestion.loaders import ExtractedDocument
from app.ingestion.service import (
    DocumentNotFoundError,
    IngestionService,
    ReindexConflictError,
)
from app.storage.models import Document


class FakeEmbedder:
    def __init__(self, dimensions=2, failure=None):
        self.dimensions = dimensions
        self.failure = failure

    def embed(self, texts):
        if self.failure:
            raise self.failure
        return [[1.0] * self.dimensions for _ in texts]


class FakeSession:
    def __init__(self, document=None, duplicate=None, fail_commit=False):
        self.document = document
        self.duplicate = duplicate
        self.fail_commit = fail_commit
        self.added = []
        self.executed = []
        self.committed = False
        self.rolled_back = False
        self._snapshot = None

    def scalar(self, statement):
        return self.duplicate

    def get(self, model, document_id):
        return self.document if self.document and self.document.id == document_id else None

    def add(self, value):
        self.added.append(value)

    def flush(self):
        return None

    def execute(self, statement):
        self.executed.append(statement)
        if self.document and self._snapshot is None:
            self._snapshot = (
                self.document.filename,
                self.document.source_type,
                self.document.content_hash,
                self.document.status,
                self.document.metadata_json,
            )

    def commit(self):
        if self.fail_commit:
            raise RuntimeError("commit failed")
        self.committed = True

    def expire(self, instance, attributes):
        return None

    def rollback(self):
        self.rolled_back = True
        if self.document and self._snapshot:
            (
                self.document.filename,
                self.document.source_type,
                self.document.content_hash,
                self.document.status,
                self.document.metadata_json,
            ) = self._snapshot


def make_settings(upload_dir: Path):
    return SimpleNamespace(
        upload_dir=upload_dir,
        max_upload_bytes=1_000_000,
        chunk_size=20,
        chunk_overlap=2,
        embedding_model="test-model",
        embedding_model_revision="test-revision",
        embedding_dimensions=2,
    )


def test_file_parse_failure_removes_temporary_upload_and_rolls_back(tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.service.get_settings", lambda: make_settings(tmp_path))
    monkeypatch.setattr(
        "app.ingestion.service.extract_file",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("bad PDF")),
    )
    session = FakeSession()
    service = IngestionService(embedder=FakeEmbedder())

    with pytest.raises(RuntimeError, match="bad PDF"):
        service.ingest_file(session, "broken.pdf", b"broken")

    assert list(tmp_path.iterdir()) == []
    assert session.rolled_back


def test_file_indexing_validates_vector_dimensions_and_cleans_file(tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.service.get_settings", lambda: make_settings(tmp_path))
    monkeypatch.setattr(
        "app.ingestion.service.extract_file",
        lambda path, source_uri=None: ExtractedDocument(
            "synthetic source sentence",
            "evidence.txt",
            "text",
            source_uri or str(path),
            [(None, "synthetic source sentence")],
        ),
    )
    session = FakeSession()
    service = IngestionService(embedder=FakeEmbedder(dimensions=3))

    with pytest.raises(RuntimeError, match="unexpected dimension"):
        service.ingest_file(session, "evidence.txt", b"synthetic source sentence")

    assert list(tmp_path.iterdir()) == []
    assert session.rolled_back
    assert session.added == []


@pytest.mark.parametrize(
    ("filename", "content", "source_type"),
    [
        ("guide.txt", b"synthetic text evidence", "text"),
        ("guide.md", b"# Guide\n\nsynthetic markdown evidence", "markdown"),
    ],
)
def test_supported_text_files_flow_through_ingestion(
    tmp_path, monkeypatch, filename, content, source_type
):
    monkeypatch.setattr("app.ingestion.service.get_settings", lambda: make_settings(tmp_path))
    service = IngestionService(embedder=FakeEmbedder())
    session = FakeSession()

    document = service.ingest_file(session, filename, content)

    assert document.source_type == source_type
    assert document.filename == filename
    assert document.status == "indexed"
    assert document.file_path is not None
    assert Path(document.file_path).is_file()
    assert document.metadata_json["indexing"]["embedding"] == {
        "model": "test-model",
        "revision": "test-revision",
        "dimensions": 2,
    }
    assert document.metadata_json["indexing"]["chunking"] == {
        "chunk_size": 20,
        "chunk_overlap": 2,
    }


def test_pdf_and_docx_files_flow_through_ingestion(tmp_path, monkeypatch):
    pdf = pymupdf.open()
    pdf.new_page().insert_text((72, 72), "synthetic PDF evidence")
    pdf_bytes = pdf.tobytes()
    pdf.close()

    word_doc = DocxDocument()
    word_doc.add_paragraph("synthetic DOCX evidence")
    docx_buffer = BytesIO()
    word_doc.save(docx_buffer)
    docx_bytes = docx_buffer.getvalue()

    monkeypatch.setattr("app.ingestion.service.get_settings", lambda: make_settings(tmp_path))
    service = IngestionService(embedder=FakeEmbedder())

    pdf_result = service.ingest_file(FakeSession(), "guide.pdf", pdf_bytes)
    docx_result = service.ingest_file(FakeSession(), "guide.docx", docx_bytes)

    assert pdf_result.source_type == "pdf"
    assert pdf_result.filename == "guide.pdf"
    assert docx_result.source_type == "docx"
    assert docx_result.filename == "guide.docx"
    assert pdf_result.status == docx_result.status == "indexed"


def test_duplicate_upload_is_idempotent_and_removes_temporary_copy(tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.service.get_settings", lambda: make_settings(tmp_path))
    duplicate = Document(
        id="existing",
        filename="evidence.txt",
        source_type="text",
        source_uri="evidence.txt",
        content_hash="existing-hash",
        status="indexed",
    )
    monkeypatch.setattr(
        "app.ingestion.service.extract_file",
        lambda path, source_uri=None: ExtractedDocument(
            "same text", "evidence.txt", "text", source_uri or str(path), [(None, "same text")]
        ),
    )
    session = FakeSession(duplicate=duplicate)
    service = IngestionService(embedder=FakeEmbedder())

    result = service.ingest_file_result(session, "evidence.txt", b"same text")

    assert result.document is duplicate
    assert result.created is False
    assert list(tmp_path.iterdir()) == []
    assert session.added == []


def test_orphan_reconciliation_removes_only_old_managed_unreferenced_files(tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.service.get_settings", lambda: make_settings(tmp_path))
    referenced = tmp_path / f"{'a' * 32}.txt"
    orphan = tmp_path / f"{'b' * 32}.pdf"
    recent = tmp_path / f"{'c' * 32}.md"
    unmanaged = tmp_path / "customer-notes.txt"
    for path in (referenced, orphan, recent, unmanaged):
        path.write_text("source", encoding="utf-8")
    old_time = time.time() - 2 * 60 * 60
    os.utime(referenced, (old_time, old_time))
    os.utime(orphan, (old_time, old_time))
    os.utime(unmanaged, (old_time, old_time))

    class Session:
        def scalars(self, statement):
            return iter([str(referenced)])

    result = IngestionService(embedder=FakeEmbedder()).reconcile_orphaned_uploads(Session())

    assert result == {"removed": 1, "pending": 0}
    assert referenced.exists()
    assert recent.exists()
    assert unmanaged.exists()
    assert not orphan.exists()


def make_indexed_document(source_path: Path) -> Document:
    return Document(
        id="doc-1",
        filename="manual.txt",
        source_type="text",
        source_uri="manual.txt",
        content_hash="old-hash",
        file_path=str(source_path),
        status="indexed",
    )


def test_reindex_replaces_index_and_preserves_document_id(tmp_path, monkeypatch):
    source = tmp_path / "stored-source.txt"
    source.write_text("latest source", encoding="utf-8")
    monkeypatch.setattr("app.ingestion.service.get_settings", lambda: make_settings(tmp_path))
    monkeypatch.setattr(
        "app.ingestion.service.extract_file",
        lambda path, source_uri=None: ExtractedDocument(
            "latest source",
            "opaque-name.txt",
            "text",
            source_uri or str(path),
            [(None, "latest source")],
        ),
    )
    document = make_indexed_document(source)
    session = FakeSession(document=document)
    service = IngestionService(embedder=FakeEmbedder())

    result = service.reindex(session, "doc-1")

    assert result.id == "doc-1"
    assert result.filename == "manual.txt"
    assert result.content_hash != "old-hash"
    assert result.status == "indexed"
    assert session.executed
    assert session.committed
    assert not session.rolled_back


def test_reindex_embedding_failure_does_not_delete_old_chunks(tmp_path, monkeypatch):
    source = tmp_path / "stored-source.txt"
    source.write_text("latest source", encoding="utf-8")
    monkeypatch.setattr("app.ingestion.service.get_settings", lambda: make_settings(tmp_path))
    monkeypatch.setattr(
        "app.ingestion.service.extract_file",
        lambda path, source_uri=None: ExtractedDocument(
            "latest source",
            "opaque-name.txt",
            "text",
            source_uri or str(path),
            [(None, "latest source")],
        ),
    )
    document = make_indexed_document(source)
    session = FakeSession(document=document)
    service = IngestionService(embedder=FakeEmbedder(failure=RuntimeError("model failed")))

    with pytest.raises(RuntimeError, match="model failed"):
        service.reindex(session, "doc-1")

    assert not session.executed
    assert document.content_hash == "old-hash"
    assert session.rolled_back


def test_reindex_duplicate_content_is_conflict_without_mutation(tmp_path, monkeypatch):
    source = tmp_path / "stored-source.txt"
    source.write_text("latest source", encoding="utf-8")
    monkeypatch.setattr("app.ingestion.service.get_settings", lambda: make_settings(tmp_path))
    monkeypatch.setattr(
        "app.ingestion.service.extract_file",
        lambda path, source_uri=None: ExtractedDocument(
            "latest source",
            "opaque-name.txt",
            "text",
            source_uri or str(path),
            [(None, "latest source")],
        ),
    )
    document = make_indexed_document(source)
    duplicate = Document(
        id="doc-2",
        filename="other.txt",
        source_type="text",
        source_uri="other.txt",
        content_hash="other-hash",
        status="indexed",
    )
    session = FakeSession(document=document, duplicate=duplicate)
    service = IngestionService(embedder=FakeEmbedder())

    with pytest.raises(ReindexConflictError, match="already indexed"):
        service.reindex(session, "doc-1")

    assert document.content_hash == "old-hash"
    assert not session.executed
    assert session.rolled_back


def test_reindex_missing_document_is_not_found():
    with pytest.raises(DocumentNotFoundError):
        IngestionService(embedder=FakeEmbedder()).reindex(FakeSession(), "missing")


def test_reindex_missing_source_is_conflict_without_mutation(tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.service.get_settings", lambda: make_settings(tmp_path))
    document = make_indexed_document(tmp_path / "missing.txt")
    session = FakeSession(document=document)

    with pytest.raises(ReindexConflictError, match="source file is unavailable"):
        IngestionService(embedder=FakeEmbedder()).reindex(session, document.id)

    assert not session.executed
    assert document.content_hash == "old-hash"
    assert session.rolled_back


def test_reindex_commit_failure_rolls_back_document_metadata(tmp_path, monkeypatch):
    source = tmp_path / "stored-source.txt"
    source.write_text("latest source", encoding="utf-8")
    monkeypatch.setattr("app.ingestion.service.get_settings", lambda: make_settings(tmp_path))
    monkeypatch.setattr(
        "app.ingestion.service.extract_file",
        lambda path, source_uri=None: ExtractedDocument(
            "latest source",
            "opaque-name.txt",
            "text",
            source_uri or str(path),
            [(None, "latest source")],
        ),
    )
    document = make_indexed_document(source)
    session = FakeSession(document=document, fail_commit=True)

    with pytest.raises(RuntimeError, match="commit failed"):
        IngestionService(embedder=FakeEmbedder()).reindex(session, document.id)

    assert document.content_hash == "old-hash"
    assert document.filename == "manual.txt"
    assert session.rolled_back
