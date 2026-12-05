"""Idempotently index the consultancy corpus in its own source URI namespace."""

from pathlib import Path

from sqlalchemy import select

from app.ingestion.loaders import content_hash, extract_file
from app.ingestion.service import IngestionService
from app.storage.database import SessionLocal, initialize_database
from app.storage.models import Document
from evaluation.validate_consultancy_corpus import main as validate_corpus

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "consultancy"
SOURCE_NAMESPACE = "synthetic-consultancy/v1/"


def main() -> None:
    if validate_corpus() != 0:
        raise SystemExit("Consultancy corpus validation failed; nothing was indexed")

    sources = []
    for path in sorted(FIXTURE_DIR.iterdir()):
        if not path.is_file():
            continue
        source_uri = f"{SOURCE_NAMESPACE}{path.name}"
        extracted = extract_file(path, source_uri=source_uri)
        if not extracted.text.strip():
            raise SystemExit(f"Source contains no extractable text: {path.name}")
        sources.append((path, source_uri, content_hash(extracted.text)))

    initialize_database()
    ingestion = IngestionService()
    with SessionLocal() as session:
        all_before = {
            document.id: (document.content_hash, document.source_uri)
            for document in session.scalars(select(Document)).all()
        }
        expected_uris = {source_uri for _, source_uri, _ in sources}
        namespace_documents = session.scalars(
            select(Document).where(Document.source_uri.like(f"{SOURCE_NAMESPACE}%"))
        ).all()
        unexpected_uris = {doc.source_uri for doc in namespace_documents} - expected_uris
        if unexpected_uris:
            raise SystemExit(
                "The consultancy namespace contains unexpected records; refusing to modify it: "
                + ", ".join(sorted(unexpected_uris))
            )

        indexed_by_uri = {doc.source_uri: doc for doc in namespace_documents}
        for path, source_uri, digest in sources:
            existing = indexed_by_uri.get(source_uri)
            if existing and existing.content_hash != digest:
                raise SystemExit(
                    f"Indexed source has changed since seeding ({path.name}); "
                    "review and reindex it explicitly before continuing"
                )
            duplicate = session.scalar(
                select(Document).where(Document.content_hash == digest)
            )
            if duplicate and duplicate.source_uri != source_uri:
                raise SystemExit(
                    f"{path.name} duplicates content indexed as {duplicate.source_uri}; "
                    "refusing to merge corpus namespaces"
                )

        newly_indexed = []
        already_indexed = []
        for path, source_uri, digest in sources:
            if source_uri in indexed_by_uri:
                already_indexed.append(indexed_by_uri[source_uri])
                continue
            document = ingestion.ingest_file(
                session,
                path.name,
                path.read_bytes(),
                source_uri=source_uri,
            )
            if document.source_uri != source_uri or document.content_hash != digest:
                raise RuntimeError(
                    f"{path.name} did not remain in the consultancy namespace during indexing"
                )
            newly_indexed.append(document)

        final_documents = session.scalars(
            select(Document).where(Document.source_uri.like(f"{SOURCE_NAMESPACE}%"))
        ).all()
        final_by_uri = {document.source_uri: document for document in final_documents}
        if set(final_by_uri) != expected_uris:
            raise RuntimeError("Indexed consultancy namespace does not match the source corpus")
        if any(document.status != "indexed" or not document.chunks for document in final_documents):
            raise RuntimeError("One or more consultancy documents did not finish indexing")

        all_after = {
            document.id: (document.content_hash, document.source_uri)
            for document in session.scalars(select(Document)).all()
        }
        if any(all_after.get(doc_id) != record for doc_id, record in all_before.items()):
            raise RuntimeError("A pre-existing document changed during consultancy seeding")

        print(f"Namespace: {SOURCE_NAMESPACE}")
        print(f"Newly indexed: {len(newly_indexed)}")
        print(f"Already indexed unchanged: {len(already_indexed)}")
        print(f"Total consultancy documents: {len(final_documents)}")
        print(f"Total consultancy chunks: {sum(len(doc.chunks) for doc in final_documents)}")
        print(f"Pre-existing documents preserved: {len(all_before)}")
        for document in sorted(final_documents, key=lambda item: item.filename):
            print(
                f"{document.filename}: {document.id}, {document.status}, "
                f"{len(document.chunks)} chunks"
            )


if __name__ == "__main__":
    main()
