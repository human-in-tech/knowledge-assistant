from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException, Response

from app.api import routes
from app.api.schemas import QueryRequest, URLIngestRequest
from app.embeddings.indexing import IndexConfigurationMismatchError
from app.generation.providers.base import ProviderConfigurationError, ProviderError
from app.ingestion.service import DocumentNotFoundError, ReindexConflictError
from app.main import app


def test_openapi_exposes_reindex_and_compatible_query_filter():
    schema = app.openapi()

    assert "/documents/{document_id}/reindex" in schema["paths"]
    assert "post" in schema["paths"]["/documents/{document_id}/reindex"]
    query_schema = schema["components"]["schemas"]["QueryRequest"]["properties"]
    filter_schemas = query_schema["document_ids"]["anyOf"]
    array_schema = next(schema for schema in filter_schemas if schema.get("type") == "array")
    assert array_schema["minItems"] == 1
    assert array_schema["maxItems"] == 100
    assert "query" in query_schema
    assert "top_k" in query_schema


@pytest.mark.parametrize(
    ("app_mode", "can_manage"),
    [("local", True), ("demo", False)],
)
def test_capabilities_report_corpus_permissions(app_mode, can_manage, monkeypatch):
    monkeypatch.setattr(
        routes,
        "get_settings",
        lambda: SimpleNamespace(app_mode=app_mode),
    )

    assert routes.capabilities() == {
        "app_mode": app_mode,
        "can_query": True,
        "can_browse_documents": True,
        "can_manage_documents": can_manage,
    }


def test_demo_mode_rejects_document_mutations(monkeypatch):
    monkeypatch.setattr(
        routes,
        "get_settings",
        lambda: SimpleNamespace(app_mode="demo"),
    )

    with pytest.raises(HTTPException) as raised:
        routes.require_local_mode()

    assert raised.value.status_code == 403
    assert "disabled" in raised.value.detail


def test_all_mutation_endpoints_register_local_mode_guard():
    protected_operations = {
        ("/documents/upload", "POST"),
        ("/documents/ingest", "POST"),
        ("/documents/{document_id}", "DELETE"),
        ("/documents/{document_id}/reindex", "POST"),
    }
    registered_operations = set()

    for route in routes.router.routes:
        for method in getattr(route, "methods", set()):
            operation = (getattr(route, "path", ""), method)
            if operation in protected_operations:
                registered_operations.add(operation)
                assert any(
                    dependency.call is routes.require_local_mode
                    for dependency in route.dependant.dependencies
                )

    assert registered_operations == protected_operations


@pytest.mark.parametrize(
    ("error", "status_code"),
    [(DocumentNotFoundError("missing"), 404), (ReindexConflictError("conflict"), 409)],
)
def test_reindex_route_maps_document_errors(error, status_code, monkeypatch):
    class FakeIngestionService:
        def reindex(self, session, document_id):
            raise error

    monkeypatch.setattr(routes, "IngestionService", FakeIngestionService)

    with pytest.raises(HTTPException) as raised:
        routes.reindex_document("doc-1", session=None)

    assert raised.value.status_code == status_code


def test_query_route_forwards_document_filter(monkeypatch):
    observed = {}

    class FakePipeline:
        def query(self, session, question, top_k, document_ids):
            observed["request"] = (question, top_k, document_ids)
            return {
                "answer": "answer",
                "citations": [],
                "retrieved_chunks": [],
                "model": None,
                "usage": {},
                "abstained": True,
            }

    monkeypatch.setattr(routes, "RAGPipeline", FakePipeline)
    monkeypatch.setattr(
        routes,
        "get_settings",
        lambda: SimpleNamespace(app_mode="local"),
    )

    routes.query(
        QueryRequest(query="question", top_k=3, document_ids=["doc-1"]), session=None
    )

    assert observed["request"] == ("question", 3, ["doc-1"])


def test_demo_query_limit_rejects_before_calling_the_model(monkeypatch):
    class FakePipeline:
        def query(self, *args, **kwargs):
            pytest.fail("model query must not run after the shared daily limit is reached")

    monkeypatch.setattr(
        routes,
        "get_settings",
        lambda: SimpleNamespace(app_mode="demo", demo_daily_query_limit=40),
    )
    monkeypatch.setattr(routes, "reserve_demo_query", lambda *args, **kwargs: False)
    monkeypatch.setattr(routes, "RAGPipeline", FakePipeline)

    with pytest.raises(HTTPException) as raised:
        routes.query(QueryRequest(query="question"), session=SimpleNamespace())

    assert raised.value.status_code == 429


@pytest.mark.parametrize(
    ("error", "status_code"),
    [(ProviderConfigurationError("missing key"), 503), (ProviderError("provider offline"), 502)],
)
def test_query_route_maps_provider_failures(error, status_code, monkeypatch):
    class FakePipeline:
        def query(self, *args, **kwargs):
            raise error

    monkeypatch.setattr(routes, "RAGPipeline", FakePipeline)
    monkeypatch.setattr(
        routes,
        "get_settings",
        lambda: SimpleNamespace(app_mode="local"),
    )

    with pytest.raises(HTTPException) as raised:
        routes.query(QueryRequest(query="question"), session=None)

    assert raised.value.status_code == status_code
    if isinstance(error, ProviderError):
        assert raised.value.detail == "provider offline"


def test_web_ingest_network_failure_is_a_gateway_error(monkeypatch):
    class FakeIngestionService:
        def ingest_url_result(self, session, url):
            raise httpx.ConnectError("offline")

    monkeypatch.setattr(routes, "IngestionService", FakeIngestionService)

    with pytest.raises(HTTPException) as raised:
        routes.ingest_url(
            URLIngestRequest(url="https://example.test"), Response(), session=None
        )

    assert raised.value.status_code == 502


def test_url_ingest_reports_duplicate_as_existing_record(monkeypatch):
    class FakeIngestionService:
        def ingest_url_result(self, session, url):
            return SimpleNamespace(
                created=False,
                document=SimpleNamespace(
                    id="doc-1",
                    filename="Example",
                    source_type="web",
                    source_uri=url,
                    status="indexed",
                    created_at=None,
                    chunks=[],
                ),
            )

    monkeypatch.setattr(routes, "IngestionService", FakeIngestionService)
    response = Response(status_code=201)

    result = routes.ingest_url(
        URLIngestRequest(url="https://example.test/page"), response, session=None
    )

    assert response.status_code == 200
    assert result["created"] is False
    assert result["filename"] == "Example"


def test_query_reports_index_configuration_mismatch_as_conflict(monkeypatch):
    class FakePipeline:
        def query(self, *args, **kwargs):
            raise IndexConfigurationMismatchError("re-index the corpus")

    monkeypatch.setattr(routes, "RAGPipeline", FakePipeline)
    monkeypatch.setattr(
        routes,
        "get_settings",
        lambda: SimpleNamespace(app_mode="local"),
    )

    with pytest.raises(HTTPException) as raised:
        routes.query(QueryRequest(query="question"), session=None)

    assert raised.value.status_code == 409
    assert raised.value.detail == "re-index the corpus"


@pytest.mark.parametrize("cleanup_fails", [False, True])
def test_delete_reports_database_deletion_and_file_cleanup_outcome(
    cleanup_fails, tmp_path, monkeypatch, caplog
):
    source = tmp_path / f"{'a' * 32}.txt"
    source.write_text("source", encoding="utf-8")
    document = SimpleNamespace(id="doc-1", file_path=str(source))

    class FakeSession:
        def get(self, model, document_id):
            assert document_id == "doc-1"
            return document

        def delete(self, selected):
            assert selected is document

        def commit(self):
            return None

    monkeypatch.setattr(
        routes,
        "get_settings",
        lambda: SimpleNamespace(upload_dir=tmp_path),
    )
    if cleanup_fails:
        monkeypatch.setattr(
            Path,
            "unlink",
            lambda *args, **kwargs: (_ for _ in ()).throw(PermissionError("locked")),
        )

    result = routes.delete_document("doc-1", session=FakeSession())

    assert result["deleted"] is True
    assert result["cleanup_pending"] is cleanup_fails
    assert source.exists() is cleanup_fails
    if cleanup_fails:
        assert str(tmp_path) not in caplog.text
