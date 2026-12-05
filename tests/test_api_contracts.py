import httpx
import pytest
from fastapi import HTTPException

from app.api import routes
from app.api.schemas import QueryRequest, URLIngestRequest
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

    routes.query(
        QueryRequest(query="question", top_k=3, document_ids=["doc-1"]), session=None
    )

    assert observed["request"] == ("question", 3, ["doc-1"])


@pytest.mark.parametrize(
    ("error", "status_code"),
    [(ProviderConfigurationError("missing key"), 503), (ProviderError("provider offline"), 502)],
)
def test_query_route_maps_provider_failures(error, status_code, monkeypatch):
    class FakePipeline:
        def query(self, *args, **kwargs):
            raise error

    monkeypatch.setattr(routes, "RAGPipeline", FakePipeline)

    with pytest.raises(HTTPException) as raised:
        routes.query(QueryRequest(query="question"), session=None)

    assert raised.value.status_code == status_code
    if isinstance(error, ProviderError):
        assert raised.value.detail == "provider offline"


def test_web_ingest_network_failure_is_a_gateway_error(monkeypatch):
    class FakeIngestionService:
        def ingest_url(self, session, url):
            raise httpx.ConnectError("offline")

    monkeypatch.setattr(routes, "IngestionService", FakeIngestionService)

    with pytest.raises(HTTPException) as raised:
        routes.ingest_url(URLIngestRequest(url="https://example.test"), session=None)

    assert raised.value.status_code == 502
