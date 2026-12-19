import logging
import time
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.api.rate_limit import reserve_demo_query
from app.api.schemas import (
    CapabilitiesResponse,
    DeleteDocumentResponse,
    DocumentDetail,
    DocumentIngestResponse,
    DocumentSummary,
    HealthResponse,
    QueryRequest,
    QueryResponse,
    URLIngestRequest,
)
from app.core.config import get_settings
from app.embeddings.indexing import IndexConfigurationMismatchError
from app.generation.providers.base import ProviderConfigurationError, ProviderError
from app.ingestion.service import (
    DocumentNotFoundError,
    IngestionService,
    ReindexConflictError,
)
from app.rag.pipeline import RAGPipeline
from app.storage.database import get_session
from app.storage.models import Document, DocumentChunk

router = APIRouter()
logger = logging.getLogger(__name__)


def require_local_mode() -> None:
    if get_settings().app_mode == "demo":
        raise HTTPException(
            status_code=403,
            detail="Corpus changes are disabled in the public demo.",
        )


@router.get("/capabilities", response_model=CapabilitiesResponse)
def capabilities():
    app_mode = get_settings().app_mode
    return {
        "app_mode": app_mode,
        "can_query": True,
        "can_browse_documents": True,
        "can_manage_documents": app_mode == "local",
    }


@router.get("/health", response_model=HealthResponse)
def health(session: Session = Depends(get_session)):
    try:
        session.execute(text("SELECT 1"))
        return {"status": "ok", "database": "connected"}
    except Exception as exc:
        logger.exception("Health check database failure")
        raise HTTPException(status_code=503, detail="Database unavailable") from exc


@router.post(
    "/documents/upload",
    status_code=201,
    response_model=DocumentIngestResponse,
    responses={200: {"model": DocumentIngestResponse}},
    dependencies=[Depends(require_local_mode)],
)
async def upload_document(
    response: Response,
    file: UploadFile = File(...),
    session: Session = Depends(get_session),
):
    content = await file.read(get_settings().max_upload_bytes + 1)
    if not file.filename:
        raise HTTPException(400, "Filename is required")
    try:
        result = IngestionService().ingest_file_result(session, file.filename, content)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        logger.exception("Document ingestion failed", extra={"document_filename": file.filename})
        raise HTTPException(500, "Document ingestion failed") from exc
    response.status_code = 201 if result.created else 200
    return {**document_response(result.document), "created": result.created}


@router.post(
    "/documents/ingest",
    status_code=201,
    response_model=DocumentIngestResponse,
    responses={200: {"model": DocumentIngestResponse}},
    dependencies=[Depends(require_local_mode)],
)
def ingest_url(
    request: URLIngestRequest,
    response: Response,
    session: Session = Depends(get_session),
):
    try:
        result = IngestionService().ingest_url_result(session, request.url)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except httpx.HTTPError as exc:
        logger.warning(
            "Website fetch failed", extra={"error_type": type(exc).__name__}
        )
        raise HTTPException(502, "Could not fetch webpage") from None
    except Exception as exc:
        logger.error(
            "Website ingestion failed", extra={"error_type": type(exc).__name__}
        )
        raise HTTPException(500, "Website ingestion failed") from None
    response.status_code = 201 if result.created else 200
    return {**document_response(result.document), "created": result.created}


@router.get("/documents", response_model=list[DocumentSummary])
def list_documents(session: Session = Depends(get_session)):
    chunk_counts = (
        select(
            DocumentChunk.document_id.label("document_id"),
            func.count(DocumentChunk.id).label("chunk_count"),
        )
        .group_by(DocumentChunk.document_id)
        .subquery()
    )
    rows = session.execute(
        select(Document, func.coalesce(chunk_counts.c.chunk_count, 0))
        .outerjoin(chunk_counts, chunk_counts.c.document_id == Document.id)
        .order_by(Document.created_at.desc())
    ).all()
    return [document_response(doc, int(chunk_count)) for doc, chunk_count in rows]


@router.get("/documents/{document_id}", response_model=DocumentDetail)
def get_document(document_id: str, session: Session = Depends(get_session)):
    doc = session.get(Document, document_id)
    if not doc:
        raise HTTPException(404, "Document not found")
    result = document_response(doc, len(doc.chunks))
    result["chunks"] = [
        {
            "id": c.id,
            "chunk_index": c.chunk_index,
            "page_number": c.page_number,
            "content": c.content,
        }
        for c in doc.chunks
    ]
    return result


@router.delete(
    "/documents/{document_id}",
    response_model=DeleteDocumentResponse,
    dependencies=[Depends(require_local_mode)],
)
def delete_document(document_id: str, session: Session = Depends(get_session)):
    doc = session.get(Document, document_id)
    if not doc:
        raise HTTPException(404, "Document not found")
    file_path = Path(doc.file_path) if doc.file_path else None
    session.delete(doc)
    session.commit()
    cleanup_pending = False
    if file_path and file_path.exists():
        upload_root = get_settings().upload_dir.resolve()
        try:
            safe_path = file_path.resolve(strict=True)
            safe_path.relative_to(upload_root)
            safe_path.unlink(missing_ok=True)
        except (OSError, ValueError):
            cleanup_pending = True
            logger.warning(
                "Document deleted but uploaded source cleanup is pending",
                extra={"document_id": document_id, "orphan_filename": file_path.name},
            )
    return {"deleted": True, "cleanup_pending": cleanup_pending}


@router.post(
    "/documents/{document_id}/reindex",
    response_model=DocumentSummary,
    dependencies=[Depends(require_local_mode)],
)
def reindex_document(document_id: str, session: Session = Depends(get_session)):
    try:
        document = IngestionService().reindex(session, document_id)
    except DocumentNotFoundError as exc:
        raise HTTPException(404, "Document not found") from exc
    except ReindexConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except httpx.HTTPError as exc:
        logger.warning(
            "Document source could not be fetched",
            extra={"document_id": document_id, "error_type": type(exc).__name__},
        )
        raise HTTPException(502, "Could not fetch the document source") from None
    except Exception as exc:
        logger.error(
            "Document re-indexing failed",
            extra={"document_id": document_id, "error_type": type(exc).__name__},
        )
        raise HTTPException(500, "Document re-indexing failed; check service logs") from exc
    return document_response(document)


@router.post("/query", response_model=QueryResponse)
def query(request: QueryRequest, session: Session = Depends(get_session)):
    started = time.perf_counter()
    settings = get_settings()
    if settings.app_mode == "demo":
        try:
            allowed = reserve_demo_query(
                session,
                limit=settings.demo_daily_query_limit,
            )
        except Exception as exc:
            session.rollback()
            logger.exception("Public demo query budget could not be checked")
            raise HTTPException(
                status_code=503,
                detail="The demo is temporarily unavailable. Please try again later.",
            ) from exc
        if not allowed:
            raise HTTPException(
                status_code=429,
                detail="The public demo has reached today's query limit. Please try again tomorrow.",
            )
    try:
        result = RAGPipeline().query(
            session, request.query, request.top_k, request.document_ids
        )
    except ProviderConfigurationError as exc:
        logger.exception("Query pipeline configuration error")
        raise HTTPException(503, str(exc)) from exc
    except ProviderError as exc:
        logger.exception("Query provider failed")
        raise HTTPException(502, str(exc)) from exc
    except IndexConfigurationMismatchError as exc:
        logger.warning("Query blocked by index configuration mismatch")
        raise HTTPException(409, str(exc)) from exc
    except RuntimeError as exc:
        logger.exception("Query pipeline configuration error")
        raise HTTPException(503, str(exc)) from exc
    except Exception as exc:
        logger.exception("Query pipeline failed")
        raise HTTPException(502, "Query pipeline failed; check service logs") from exc
    result["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
    logger.info(
        "Query completed",
        extra={
            "latency_ms": result["latency_ms"],
            "retrieved_count": len(result["retrieved_chunks"]),
            "abstained": result["abstained"],
        },
    )
    return result


def document_response(doc: Document, chunk_count: int | None = None) -> dict:
    return {
        "id": doc.id,
        "filename": doc.filename,
        "source_type": doc.source_type,
        "source_uri": doc.source_uri,
        "status": doc.status,
        "created_at": doc.created_at.isoformat() if doc.created_at else None,
        "chunk_count": len(doc.chunks) if chunk_count is None else chunk_count,
    }
