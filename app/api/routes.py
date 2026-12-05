import logging
import time
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.api.schemas import QueryRequest, URLIngestRequest
from app.core.config import get_settings
from app.generation.providers.base import ProviderConfigurationError, ProviderError
from app.ingestion.service import (
    DocumentNotFoundError,
    IngestionService,
    ReindexConflictError,
)
from app.rag.pipeline import RAGPipeline
from app.storage.database import get_session
from app.storage.models import Document

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/health")
def health(session: Session = Depends(get_session)):
    try:
        session.execute(text("SELECT 1"))
        return {"status": "ok", "database": "connected"}
    except Exception as exc:
        logger.exception("Health check database failure")
        raise HTTPException(status_code=503, detail="Database unavailable") from exc


@router.post("/documents/upload", status_code=201)
async def upload_document(file: UploadFile = File(...), session: Session = Depends(get_session)):
    content = await file.read(get_settings().max_upload_bytes + 1)
    if not file.filename:
        raise HTTPException(400, "Filename is required")
    try:
        document = IngestionService().ingest_file(session, file.filename, content)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        logger.exception("Document ingestion failed", extra={"document_filename": file.filename})
        raise HTTPException(500, "Document ingestion failed") from exc
    return document_response(document)


@router.post("/documents/ingest", status_code=201)
def ingest_url(request: URLIngestRequest, session: Session = Depends(get_session)):
    try:
        document = IngestionService().ingest_url(session, request.url)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except httpx.HTTPError as exc:
        logger.exception("Website fetch failed", extra={"url": request.url})
        raise HTTPException(502, "Could not fetch webpage") from exc
    except Exception as exc:
        logger.exception("Website ingestion failed", extra={"url": request.url})
        raise HTTPException(500, "Website ingestion failed") from exc
    return document_response(document)


@router.get("/documents")
def list_documents(session: Session = Depends(get_session)):
    docs = session.scalars(select(Document).order_by(Document.created_at.desc())).all()
    return [document_response(doc) for doc in docs]


@router.get("/documents/{document_id}")
def get_document(document_id: str, session: Session = Depends(get_session)):
    doc = session.get(Document, document_id)
    if not doc:
        raise HTTPException(404, "Document not found")
    result = document_response(doc)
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


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(document_id: str, session: Session = Depends(get_session)):
    doc = session.get(Document, document_id)
    if not doc:
        raise HTTPException(404, "Document not found")
    file_path = Path(doc.file_path) if doc.file_path else None
    session.delete(doc)
    session.commit()
    if file_path and file_path.exists():
        file_path.unlink(missing_ok=True)


@router.post("/documents/{document_id}/reindex")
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
        logger.exception("Document source could not be fetched", extra={"document_id": document_id})
        raise HTTPException(502, "Could not fetch the document source") from exc
    except Exception as exc:
        logger.exception("Document re-indexing failed", extra={"document_id": document_id})
        raise HTTPException(500, "Document re-indexing failed; check service logs") from exc
    return document_response(document)


@router.post("/query")
def query(request: QueryRequest, session: Session = Depends(get_session)):
    started = time.perf_counter()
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


def document_response(doc: Document) -> dict:
    return {
        "id": doc.id,
        "filename": doc.filename,
        "source_type": doc.source_type,
        "source_uri": doc.source_uri,
        "status": doc.status,
        "created_at": doc.created_at.isoformat() if doc.created_at else None,
        "chunk_count": len(doc.chunks),
    }
