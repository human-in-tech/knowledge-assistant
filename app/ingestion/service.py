import logging
import uuid
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.embeddings.sentence_transformers import SentenceTransformerEmbeddings
from app.ingestion.loaders import ExtractedDocument, content_hash, extract_file, extract_webpage
from app.processing.chunker import chunk_text
from app.storage.models import Document, DocumentChunk

logger = logging.getLogger(__name__)


class DocumentNotFoundError(LookupError):
    """Raised when a requested document does not exist."""


class ReindexConflictError(RuntimeError):
    """Raised when a document cannot be re-indexed without losing consistency."""


class IngestionService:
    def __init__(self, embedder=None):
        self.settings = get_settings()
        self.embedder = embedder or SentenceTransformerEmbeddings()

    def ingest_file(
        self,
        session: Session,
        filename: str,
        content: bytes,
        source_uri: str | None = None,
    ) -> Document:
        if len(content) > self.settings.max_upload_bytes:
            raise ValueError("File exceeds configured upload size limit")
        suffix = Path(filename).suffix.lower()
        safe_name = Path(filename.replace("\\", "/")).name
        if suffix not in {".pdf", ".docx", ".txt", ".md", ".markdown"}:
            raise ValueError("Unsupported file type")
        target_dir = self.settings.upload_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f"{uuid.uuid4().hex}{suffix}"
        try:
            target.write_bytes(content)
            extracted = extract_file(target, source_uri=source_uri or safe_name)
            extracted.filename = safe_name
            if not extracted.text:
                raise ValueError("Document contains no extractable text")
            document = self._index(session, extracted, str(target))
        except Exception:
            session.rollback()
            self._cleanup_upload(target)
            raise
        if document.file_path != str(target):
            self._cleanup_upload(target)
        return document

    def ingest_url(self, session: Session, url: str) -> Document:
        try:
            extracted = extract_webpage(url)
            if not extracted.text:
                raise ValueError("Webpage contains no extractable text")
            return self._index(session, extracted)
        except Exception:
            session.rollback()
            raise

    def reindex(self, session: Session, document_id: str) -> Document:
        document = session.get(Document, document_id)
        if document is None:
            raise DocumentNotFoundError(document_id)
        try:
            if document.file_path:
                source_path = Path(document.file_path)
                if not source_path.is_file():
                    raise ReindexConflictError("The stored source file is unavailable")
                extracted = extract_file(source_path, source_uri=document.source_uri)
                # The stored path is an opaque UUID; citations should retain the uploaded name.
                if document.source_type != "web":
                    extracted.filename = document.filename
            elif document.source_type == "web" and document.source_uri:
                extracted = extract_webpage(document.source_uri)
            else:
                raise ReindexConflictError("This document has no reusable source")

            if not extracted.text:
                raise ValueError("Document contains no extractable text")

            digest = content_hash(extracted.text)
            duplicate = session.scalar(
                select(Document).where(
                    Document.content_hash == digest,
                    Document.id != document.id,
                )
            )
            if duplicate:
                raise ReindexConflictError(
                    f"The refreshed content is already indexed as '{duplicate.filename}'"
                )

            chunks = self._chunks(extracted)
            vectors = self._embed_chunks(chunks)
            session.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
            document.filename = extracted.filename
            document.source_type = extracted.source_type
            document.source_uri = extracted.source_uri
            document.content_hash = digest
            document.status = "processing"
            self._add_chunks(session, document.id, chunks, vectors)
            document.status = "indexed"
            session.commit()
            session.expire(document, ["chunks"])
            return document
        except (ReindexConflictError, ValueError):
            session.rollback()
            raise
        except Exception:
            session.rollback()
            logger.exception("Document re-indexing failed", extra={"document_id": document.id})
            raise

    def _index(
        self, session: Session, extracted: ExtractedDocument, file_path: str | None = None
    ) -> Document:
        try:
            digest = content_hash(extracted.text)
            duplicate = session.scalar(select(Document).where(Document.content_hash == digest))
            if duplicate:
                return duplicate

            chunks = self._chunks(extracted)
            vectors = self._embed_chunks(chunks)
            document = Document(
                id=str(uuid.uuid4()),
                filename=extracted.filename,
                source_type=extracted.source_type,
                source_uri=extracted.source_uri,
                content_hash=digest,
                file_path=file_path,
                status="processing",
            )
            session.add(document)
            session.flush()
            self._add_chunks(session, document.id, chunks, vectors)
            document.status = "indexed"
            session.commit()
            return document
        except Exception:
            session.rollback()
            logger.exception("Document indexing failed", extra={"source_uri": extracted.source_uri})
            raise

    def _chunks(self, extracted: ExtractedDocument) -> list[tuple[str, int | None]]:
        return [
            (content, page_number)
            for page_number, text in extracted.page_texts
            for content in chunk_text(text, self.settings.chunk_size, self.settings.chunk_overlap)
        ]

    def _embed_chunks(self, chunks: list[tuple[str, int | None]]) -> list[list[float]]:
        if not chunks:
            raise ValueError("Document contains no extractable text")
        vectors = self.embedder.embed([content for content, _ in chunks])
        if len(vectors) != len(chunks):
            raise RuntimeError("Embedding provider returned an unexpected number of vectors")
        if any(len(vector) != self.settings.embedding_dimensions for vector in vectors):
            raise RuntimeError("Embedding provider returned a vector with an unexpected dimension")
        return vectors

    @staticmethod
    def _cleanup_upload(path: Path) -> None:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logger.exception("Temporary upload cleanup failed", extra={"upload_path": str(path)})

    @staticmethod
    def _add_chunks(
        session: Session,
        document_id: str,
        chunks: list[tuple[str, int | None]],
        vectors: list[list[float]],
    ) -> None:
        for index, ((content, page_number), vector) in enumerate(zip(chunks, vectors)):
            session.add(
                DocumentChunk(
                    id=str(uuid.uuid4()),
                    document_id=document_id,
                    chunk_index=index,
                    content=content,
                    embedding=vector,
                    page_number=page_number,
                )
            )
