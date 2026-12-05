import os
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.ingestion.loaders import ExtractedDocument
from app.ingestion.service import IngestionService
from app.retrieval.service import RetrievalService
from app.storage.database import Base
from app.storage.models import Document, DocumentChunk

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
