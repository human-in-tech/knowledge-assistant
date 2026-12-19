import pytest

from app.embeddings.indexing import (
    IndexConfigurationMismatchError,
    current_index_configuration,
    ensure_index_compatible,
)


class FakeEmbedder:
    def index_identity(self):
        return {"model": "example/model", "revision": "abc123"}


class FakeSession:
    def __init__(self, metadata):
        self.metadata = metadata

    def scalars(self, statement):
        return iter(self.metadata)


def settings(**overrides):
    values = {
        "embedding_dimensions": 384,
        "embedding_model_revision": None,
        "chunk_size": 900,
        "chunk_overlap": 150,
    }
    values.update(overrides)
    return type("Settings", (), values)()


def test_index_configuration_records_embedding_and_chunking_settings():
    configuration = current_index_configuration(FakeEmbedder(), settings())

    assert configuration == {
        "schema_version": 1,
        "embedding": {
            "model": "example/model",
            "revision": "abc123",
            "dimensions": 384,
        },
        "chunking": {"chunk_size": 900, "chunk_overlap": 150},
    }


def test_index_compatibility_rejects_known_configuration_mismatch():
    active = current_index_configuration(FakeEmbedder(), settings())
    session = FakeSession([{"indexing": active}, {"indexing": {**active, "schema_version": 0}}])

    with pytest.raises(IndexConfigurationMismatchError, match="Re-index the corpus"):
        ensure_index_compatible(session, FakeEmbedder(), settings())


def test_index_compatibility_allows_legacy_rows_and_logs_them(caplog):
    ensure_index_compatible(FakeSession([{}, None]), FakeEmbedder(), settings())

    assert "no saved index provenance" in caplog.text
