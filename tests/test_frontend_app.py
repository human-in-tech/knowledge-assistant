from pathlib import Path

import httpx
import pytest


def make_app_test():
    streamlit_testing = pytest.importorskip("streamlit.testing.v1")
    app_path = Path(__file__).resolve().parents[1] / "frontend" / "app.py"
    return streamlit_testing.AppTest.from_file(app_path)


def test_frontend_renders_and_reports_api_unavailable(monkeypatch):
    def offline_request(method, url, **kwargs):
        raise httpx.ConnectError("offline", request=httpx.Request(method, url))

    monkeypatch.setattr("httpx.request", offline_request)

    app = make_app_test().run()

    assert app.title[0].value == "Knowledge Assistant"
    assert any("API is not reachable" in item.value for item in app.error)


def test_frontend_reindex_button_calls_reindex_api(monkeypatch):
    calls = []

    class Response:
        is_success = True
        text = ""

        def __init__(self, payload=None):
            self.payload = payload or {}

        def json(self):
            return self.payload

    def fake_request(method, url, **kwargs):
        calls.append((method, url))
        if method == "GET":
            if url.endswith("/capabilities"):
                return Response(
                    {
                        "app_mode": "local",
                        "can_query": True,
                        "can_browse_documents": True,
                        "can_manage_documents": True,
                    }
                )
            return Response(
                [
                    {
                        "id": "doc-1",
                        "filename": "manual.txt",
                        "chunk_count": 1,
                        "status": "indexed",
                    }
                ]
            )
        return Response(
            {"id": "doc-1", "filename": "manual.txt", "chunk_count": 1, "status": "indexed"}
        )

    monkeypatch.setattr("httpx.request", fake_request)
    app = make_app_test().run()
    next(button for button in app.button if button.label == "Re-index").click().run()

    assert ("POST", "http://localhost:8000/documents/doc-1/reindex") in calls
    assert any("Re-indexed manual.txt" in item.value for item in app.success)


def test_demo_frontend_shows_guidance_without_management_controls(monkeypatch):
    class Response:
        is_success = True
        text = ""

        def __init__(self, payload=None):
            self.payload = payload or {}

        def json(self):
            return self.payload

    def fake_request(method, url, **kwargs):
        if url.endswith("/capabilities"):
            return Response(
                {
                    "app_mode": "demo",
                    "can_query": True,
                    "can_browse_documents": True,
                    "can_manage_documents": False,
                }
            )
        if url.endswith("/documents"):
            return Response(
                [
                    {
                        "id": "doc-1",
                        "filename": "editorial_governance.pdf",
                        "chunk_count": 1,
                        "status": "indexed",
                    }
                ]
            )
        return Response({"chunks": [{"content": "The Editorial Director issues the final written greenlight."}]})

    monkeypatch.setattr("httpx.request", fake_request)
    app = make_app_test().run()

    markdown = [item.value for item in app.markdown]
    buttons = [item.label for item in app.button]
    assert any("Public read-only demo" in item for item in markdown)
    assert any("synthetic" in item.lower() for item in markdown)
    assert any("final written editorial greenlight" in item.lower() for item in buttons)
    assert "Upload and index" not in buttons
    assert "Index webpage" not in buttons
    assert not any(item.startswith("Re-index") or item == "Delete" for item in buttons)
