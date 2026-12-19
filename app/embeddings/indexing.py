import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.storage.models import Document


class IndexConfigurationMismatchError(RuntimeError):
    """Raised when queries and the indexed corpus use incompatible settings."""


def current_index_configuration(embedder, settings) -> dict:
    identity_reader = getattr(embedder, "index_identity", None)
    identity = identity_reader() if callable(identity_reader) else {}
    if not isinstance(identity, dict):
        identity = {}
    return {
        "schema_version": 1,
        "embedding": {
            "model": identity.get("model") or getattr(
                embedder, "model_name", getattr(settings, "embedding_model", "unknown")
            ),
            "revision": identity.get("revision")
            or getattr(settings, "embedding_model_revision", None),
            "dimensions": settings.embedding_dimensions,
        },
        "chunking": {
            "chunk_size": getattr(settings, "chunk_size", None),
            "chunk_overlap": getattr(settings, "chunk_overlap", None),
        },
    }


def ensure_index_compatible(
    session: Session, embedder, settings, document_ids: list[str] | None = None
) -> None:
    expected = current_index_configuration(embedder, settings)
    statement = select(Document.metadata_json).where(Document.status == "indexed")
    if document_ids is not None:
        statement = statement.where(Document.id.in_(document_ids))

    legacy_count = 0
    mismatch_count = 0
    for metadata in session.scalars(statement):
        stored = metadata.get("indexing") if isinstance(metadata, dict) else None
        if not isinstance(stored, dict):
            legacy_count += 1
        elif stored != expected:
            mismatch_count += 1

    if mismatch_count:
        raise IndexConfigurationMismatchError(
            f"{mismatch_count} indexed document(s) use a different embedding or chunking "
            "configuration. Re-index the corpus with the current settings before querying."
        )

    if legacy_count:
        logging.getLogger(__name__).warning(
            "Some indexed documents have no saved index provenance",
            extra={"legacy_document_count": legacy_count},
        )
