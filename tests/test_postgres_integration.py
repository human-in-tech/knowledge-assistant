import os
import uuid
from datetime import date
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.api.rate_limit import reserve_demo_query
from app.core.config import get_settings
from app.ingestion import import_directory as directory_importer
from app.ingestion.loaders import ExtractedDocument
from app.ingestion.service import IngestionService
from app.retrieval.service import RetrievalService
from app.storage.database import Base
from app.storage.models import DailyDemoQueryUsage, Document, DocumentChunk

pytestmark = pytest.mark.integration


class FixedEmbedder:
    def __init__(self):
        self.dimensions = get_settings().embedding_dimensions

    def embed(self, texts):
        return [[1.0] + [0.0] * (self.dimensions - 1) for _ in texts]


@pytest.fixture
def postgres_session():
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests")
    database_url = make_url(database_url)
    if "connect_timeout" not in database_url.query:
        database_url = database_url.update_query_dict({"connect_timeout": "5"})
    engine = create_engine(database_url, pool_pre_ping=True)
    if engine.dialect.name != "postgresql":
        engine.dispose()
        pytest.fail("TEST_DATABASE_URL must point to PostgreSQL")

    schema = f"test_{uuid.uuid4().hex}"
    try:
        with engine.begin() as connection:
            connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        test_engine = engine.execution_options(schema_translate_map={None: schema})
        Base.metadata.create_all(test_engine)
        TestingSession = sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)
        with TestingSession() as session:
            yield session
    finally:
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        engine.dispose()


def make_extracted(content: str, filename: str = "integration.txt") -> ExtractedDocument:
    return ExtractedDocument(content, filename, "text", filename, [(None, content)])


def test_pgvector_index_retrieve_filter_and_delete(postgres_session):
    embedder = FixedEmbedder()
    ingestion = IngestionService(embedder=embedder)
    first = ingestion._index(postgres_session, make_extracted("Lumen desk opens at 08:30."))
    second = ingestion._index(
        postgres_session, make_extracted("Morrow support uses code 441.", "support.txt")
    )
    retrieval = RetrievalService(embedder=embedder)
    retrieval.settings = SimpleNamespace(
        top_k=5,
        similarity_threshold=0.25,
        min_query_term_coverage=0.0,
        retrieval_candidate_multiplier=1,
        embedding_dimensions=get_settings().embedding_dimensions,
        embedding_model=get_settings().embedding_model,
        embedding_model_revision=get_settings().embedding_model_revision,
        chunk_size=get_settings().chunk_size,
        chunk_overlap=get_settings().chunk_overlap,
    )

    all_results = retrieval.retrieve(postgres_session, "question", top_k=5)
    filtered_results = retrieval.retrieve(
        postgres_session, "question", top_k=5, document_ids=[first.id]
    )

    assert {chunk.document_id for chunk in all_results} == {first.id, second.id}
    assert {chunk.document_id for chunk in filtered_results} == {first.id}
    assert all(chunk.score == 1.0 for chunk in all_results)

    postgres_session.delete(first)
    postgres_session.commit()
    remaining_chunks = postgres_session.query(DocumentChunk).filter_by(
        document_id=first.id
    ).count()
    assert remaining_chunks == 0
    remaining_results = retrieval.retrieve(postgres_session, "question")
    assert {chunk.document_id for chunk in remaining_results} == {second.id}


def test_pgvector_reindex_rolls_back_old_chunks_and_then_replaces_them(
    postgres_session, tmp_path, monkeypatch
):
    source_path = tmp_path / "stored.txt"
    source_path.write_text("old indexed text", encoding="utf-8")
    embedder = FixedEmbedder()
    ingestion = IngestionService(embedder=embedder)
    document = ingestion._index(
        postgres_session, make_extracted("old indexed text"), file_path=str(source_path)
    )
    old_hash = document.content_hash
    old_chunk_ids = [chunk.id for chunk in document.chunks]
    monkeypatch.setattr(
        "app.ingestion.service.extract_file",
        lambda path, source_uri=None: make_extracted("new indexed text", "stored.txt"),
    )

    commit = postgres_session.commit
    monkeypatch.setattr(
        postgres_session,
        "commit",
        lambda: (_ for _ in ()).throw(RuntimeError("synthetic commit failure")),
    )
    with pytest.raises(RuntimeError, match="synthetic commit failure"):
        ingestion.reindex(postgres_session, document.id)
    monkeypatch.setattr(postgres_session, "commit", commit)
    postgres_session.expire_all()

    restored = postgres_session.get(Document, document.id)
    assert restored.content_hash == old_hash
    assert [chunk.id for chunk in restored.chunks] == old_chunk_ids

    refreshed = ingestion.reindex(postgres_session, document.id)
    assert refreshed.id == document.id
    assert refreshed.content_hash != old_hash
    assert [chunk.content for chunk in refreshed.chunks] == ["new indexed text"]


def test_folder_import_is_idempotent_queryable_and_reindexable(
    postgres_session, tmp_path, monkeypatch
):
    source_root = tmp_path / "consultancy"
    source_root.mkdir()
    (source_root / "service-level.txt").write_text(
        "Falcon client service level is 24 hours.", encoding="utf-8"
    )
    (source_root / "delivery.md").write_text(
        "The Orion delivery owner is Mira Chen.", encoding="utf-8"
    )
    (source_root / "excluded.csv").write_text("not imported", encoding="utf-8")

    active_settings = get_settings()
    upload_dir = tmp_path / "uploads"
    ingestion_settings = SimpleNamespace(
        upload_dir=upload_dir,
        max_upload_bytes=active_settings.max_upload_bytes,
        chunk_size=active_settings.chunk_size,
        chunk_overlap=active_settings.chunk_overlap,
        embedding_model=active_settings.embedding_model,
        embedding_model_revision=active_settings.embedding_model_revision,
        embedding_dimensions=active_settings.embedding_dimensions,
    )
    monkeypatch.setattr(
        "app.ingestion.service.get_settings", lambda: ingestion_settings
    )
    monkeypatch.setattr(
        directory_importer,
        "get_settings",
        lambda: SimpleNamespace(max_batch_import_files=10, max_upload_bytes=active_settings.max_upload_bytes),
    )
    monkeypatch.setattr(directory_importer, "initialize_database", lambda: None)

    class SessionScope:
        def __enter__(self):
            return postgres_session

        def __exit__(self, error_type, error, traceback):
            if error_type:
                postgres_session.rollback()

    monkeypatch.setattr(directory_importer, "SessionLocal", SessionScope)
    monkeypatch.setattr(
        directory_importer,
        "IngestionService",
        lambda: IngestionService(embedder=FixedEmbedder()),
    )

    first_run = directory_importer.import_directory(source_root, apply=True)
    second_run = directory_importer.import_directory(source_root, apply=True)

    assert first_run["counts"] == {"indexed": 2, "skipped_unsupported": 1}
    assert second_run["counts"] == {"duplicate": 2, "skipped_unsupported": 1}
    assert str(source_root) not in str(first_run)
    imported_id = next(
        entry["document_id"]
        for entry in first_run["files"]
        if entry["relative_path"] == "service-level.txt"
    )

    results = RetrievalService(embedder=FixedEmbedder()).retrieve(
        postgres_session, "What is the Falcon client service level?"
    )
    assert results
    assert results[0].document_id == imported_id

    reindexed = IngestionService(embedder=FixedEmbedder()).reindex(
        postgres_session, imported_id
    )
    assert reindexed.id == imported_id
    assert reindexed.metadata_json["indexing"]["embedding"]["dimensions"] == active_settings.embedding_dimensions


def test_demo_query_budget_is_persistent_and_enforces_daily_limit(postgres_session):
    usage_date = date(2026, 12, 19)

    assert reserve_demo_query(postgres_session, limit=2, usage_date=usage_date) is True
    assert reserve_demo_query(postgres_session, limit=2, usage_date=usage_date) is True
    assert reserve_demo_query(postgres_session, limit=2, usage_date=usage_date) is False
    assert postgres_session.get(DailyDemoQueryUsage, usage_date).query_count == 2
