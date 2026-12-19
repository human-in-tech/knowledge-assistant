import logging
import re
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.embeddings.indexing import current_index_configuration
from app.embeddings.sentence_transformers import SentenceTransformerEmbeddings
from app.ingestion.loaders import ExtractedDocument, content_hash, extract_file, extract_webpage
from app.processing.chunker import chunk_text
from app.storage.models import Document, DocumentChunk

logger = logging.getLogger(__name__)
_MANAGED_UPLOAD_NAME = re.compile(r"^[0-9a-f]{32}\.(?:pdf|docx|txt|md|markdown)$")
_ORPHAN_GRACE_SECONDS = 60 * 60


class DocumentNotFoundError(LookupError):
    """Raised when a requested document does not exist."""


class ReindexConflictError(RuntimeError):
    """Raised when a document cannot be re-indexed without losing consistency."""


@dataclass(frozen=True)
class IngestionResult:
    document: Document
    created: bool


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
        return self.ingest_file_result(session, filename, content, source_uri).document

    def ingest_file_result(
        self,
        session: Session,
        filename: str,
        content: bytes,
        source_uri: str | None = None,
    ) -> IngestionResult:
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
            document, created = self._index_with_status(session, extracted, str(target))
        except Exception:
            session.rollback()
            self._cleanup_upload(target)
            raise
        if document.file_path != str(target):
            self._cleanup_upload(target)
        return IngestionResult(document=document, created=created)

    def ingest_url(self, session: Session, url: str) -> Document:
        return self.ingest_url_result(session, url).document

    def ingest_url_result(self, session: Session, url: str) -> IngestionResult:
        try:
            extracted = extract_webpage(
                url,
                max_bytes=getattr(self.settings, "max_webpage_bytes", self.settings.max_upload_bytes),
            )
            if not extracted.text:
                raise ValueError("Webpage contains no extractable text")
            document, created = self._index_with_status(session, extracted)
            return IngestionResult(document=document, created=created)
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
                extracted = extract_webpage(
                    document.source_uri,
                    max_bytes=getattr(
                        self.settings, "max_webpage_bytes", self.settings.max_upload_bytes
                    ),
                )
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
            document.metadata_json = self._metadata_with_index_configuration(
                document.metadata_json
            )
            document.status = "processing"
            self._add_chunks(session, document.id, chunks, vectors)
            document.status = "indexed"
            session.commit()
            session.expire(document, ["chunks"])
            return document
        except (ReindexConflictError, ValueError):
            session.rollback()
            raise
        except Exception as exc:
            session.rollback()
            logger.error(
                "Document re-indexing failed",
                extra={"document_id": document.id, "error_type": type(exc).__name__},
            )
            raise

    def _index(
        self, session: Session, extracted: ExtractedDocument, file_path: str | None = None
    ) -> Document:
        document, _ = self._index_with_status(session, extracted, file_path)
        return document

    def _index_with_status(
        self, session: Session, extracted: ExtractedDocument, file_path: str | None = None
    ) -> tuple[Document, bool]:
        try:
            digest = content_hash(extracted.text)
            duplicate = session.scalar(select(Document).where(Document.content_hash == digest))
            if duplicate:
                return duplicate, False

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
                metadata_json=self._metadata_with_index_configuration(None),
            )
            session.add(document)
            session.flush()
            self._add_chunks(session, document.id, chunks, vectors)
            document.status = "indexed"
            session.commit()
            return document, True
        except Exception as exc:
            session.rollback()
            logger.error(
                "Document indexing failed",
                extra={
                    "source_type": extracted.source_type,
                    "error_type": type(exc).__name__,
                },
            )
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

    def _metadata_with_index_configuration(self, current: dict | None) -> dict:
        metadata = dict(current) if isinstance(current, dict) else {}
        metadata["indexing"] = current_index_configuration(self.embedder, self.settings)
        return metadata

    @staticmethod
    def _cleanup_upload(path: Path) -> None:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logger.exception("Temporary upload cleanup failed", extra={"upload_path": str(path)})

    def reconcile_orphaned_uploads(self, session: Session) -> dict[str, int]:
        """Remove stale upload files left behind after a committed document deletion."""
        upload_root = self.settings.upload_dir.resolve()
        if not upload_root.is_dir():
            return {"removed": 0, "pending": 0}

        referenced: set[Path] = set()
        for file_path in session.scalars(
            select(Document.file_path).where(Document.file_path.is_not(None))
        ):
            try:
                resolved = Path(file_path).resolve()
                resolved.relative_to(upload_root)
            except (OSError, RuntimeError, ValueError):
                continue
            referenced.add(resolved)

        removed = 0
        pending = 0
        for candidate in upload_root.iterdir():
            if (
                not _MANAGED_UPLOAD_NAME.fullmatch(candidate.name)
                or candidate.is_symlink()
                or not candidate.is_file()
            ):
                continue
            try:
                resolved = candidate.resolve(strict=True)
            except (OSError, RuntimeError) as exc:
                pending += 1
                logger.warning(
                    "Stale uploaded source cleanup is still pending",
                    extra={
                        "orphan_filename": candidate.name,
                        "error_type": type(exc).__name__,
                    },
                )
                continue
            try:
                resolved.relative_to(upload_root)
            except ValueError:
                continue
            if resolved in referenced:
                continue
            try:
                if candidate.stat().st_mtime > time.time() - _ORPHAN_GRACE_SECONDS:
                    continue
            except OSError:
                pending += 1
                continue
            try:
                # Unlink the direct child path; if it became a symlink after the
                # checks above, this removes the link rather than its target.
                candidate.unlink(missing_ok=True)
                removed += 1
            except OSError as exc:
                pending += 1
                logger.warning(
                    "Stale uploaded source cleanup is still pending",
                    extra={
                        "orphan_filename": candidate.name,
                        "error_type": type(exc).__name__,
                    },
                )
        if removed or pending:
            logger.info(
                "Stale uploaded source reconciliation finished",
                extra={"removed_count": removed, "pending_count": pending},
            )
        return {"removed": removed, "pending": pending}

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
