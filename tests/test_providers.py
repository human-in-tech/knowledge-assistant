from types import SimpleNamespace

import httpx
import pytest

from app.generation.providers.base import ProviderConfigurationError, ProviderError
from app.generation.providers.gemini import GeminiProvider
from app.generation.providers.openrouter import OpenRouterProvider


def test_openrouter_parses_success_and_usage(monkeypatch):
    settings = SimpleNamespace(
        openrouter_api_key="local-test-key",
        openrouter_model="test/model",
        generation_temperature=0.0,
        generation_max_tokens=200,
    )
    monkeypatch.setattr("app.generation.providers.openrouter.get_settings", lambda: settings)

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "choices": [{"message": {"content": "  grounded response  "}}],
                "model": "test/model",
                "usage": {"total_tokens": 7},
            }

    calls = []

    def fake_post(*args, **kwargs):
        calls.append((args, kwargs))
        return Response()

    monkeypatch.setattr("app.generation.providers.openrouter.httpx.post", fake_post)

    result = OpenRouterProvider().generate("question", "system")

    assert result.text == "grounded response"
    assert result.usage == {"total_tokens": 7}
    assert calls[0][1]["json"]["reasoning"] == {"enabled": False}


def test_openrouter_supports_content_parts_and_rejects_reasoning_only_completion(monkeypatch):
    settings = SimpleNamespace(
        openrouter_api_key="local-test-key",
        openrouter_model="test/model",
        generation_temperature=0.0,
        generation_max_tokens=200,
        openrouter_reasoning_enabled=False,
    )
    monkeypatch.setattr("app.generation.providers.openrouter.get_settings", lambda: settings)

    class PartsResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "choices": [
                    {
                        "message": {"content": [{"text": "grounded "}, {"text": "answer"}]},
                        "finish_reason": "stop",
                    }
                ]
            }

    monkeypatch.setattr(
        "app.generation.providers.openrouter.httpx.post", lambda *a, **k: PartsResponse()
    )

    assert OpenRouterProvider().generate("question", "system").text == "grounded answer"

    class ReasoningOnlyResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "choices": [
                    {"message": {"content": None}, "finish_reason": "length"}
                ]
            }

    monkeypatch.setattr(
        "app.generation.providers.openrouter.httpx.post",
        lambda *a, **k: ReasoningOnlyResponse(),
    )

    with pytest.raises(ProviderError, match="output token limit"):
        OpenRouterProvider().generate("question", "system")


def test_openrouter_missing_key_is_configuration_error(monkeypatch):
    monkeypatch.setattr(
        "app.generation.providers.openrouter.get_settings",
        lambda: SimpleNamespace(openrouter_api_key=None),
    )

    with pytest.raises(ProviderConfigurationError, match="OPENROUTER_API_KEY"):
        OpenRouterProvider().generate("question", "system")


def test_openrouter_timeout_is_provider_error(monkeypatch):
    settings = SimpleNamespace(
        openrouter_api_key="local-test-key",
        openrouter_model="test/model",
        generation_temperature=0.0,
        generation_max_tokens=200,
    )
    monkeypatch.setattr("app.generation.providers.openrouter.get_settings", lambda: settings)
    monkeypatch.setattr(
        "app.generation.providers.openrouter.httpx.post",
        lambda *a, **k: (_ for _ in ()).throw(httpx.TimeoutException("late")),
    )

    with pytest.raises(ProviderError, match="OpenRouter request timed out"):
        OpenRouterProvider().generate("question", "system")


def test_gemini_rejects_malformed_response(monkeypatch):
    settings = SimpleNamespace(
        gemini_api_key="local-test-key",
        gemini_model="test-model",
        generation_temperature=0.0,
        generation_max_tokens=200,
    )
    monkeypatch.setattr("app.generation.providers.gemini.get_settings", lambda: settings)

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"candidates": []}

    calls = []

    def fake_post(*args, **kwargs):
        calls.append((args, kwargs))
        return Response()

    monkeypatch.setattr("app.generation.providers.gemini.httpx.post", fake_post)

    with pytest.raises(ProviderError, match="Gemini returned an invalid response"):
        GeminiProvider().generate("question", "system")

    assert calls[0][1]["headers"]["x-goog-api-key"] == "local-test-key"
    assert "params" not in calls[0][1]


def test_openrouter_status_error_reports_status_without_wrapping_request_url(monkeypatch):
    settings = SimpleNamespace(
        openrouter_api_key="local-test-key",
        openrouter_model="test/model",
        generation_temperature=0.0,
        generation_max_tokens=200,
    )
    monkeypatch.setattr("app.generation.providers.openrouter.get_settings", lambda: settings)
    request = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
    response = httpx.Response(429, request=request)
    monkeypatch.setattr(
        "app.generation.providers.openrouter.httpx.post",
        lambda *a, **k: response,
    )

    with pytest.raises(ProviderError, match="HTTP 429") as raised:
        OpenRouterProvider().generate("question", "system")

    assert "local-test-key" not in str(raised.value)
