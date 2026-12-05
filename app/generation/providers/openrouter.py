import httpx

from app.core.config import get_settings
from app.generation.providers.base import (
    GenerationResult,
    ProviderConfigurationError,
    ProviderError,
)


class OpenRouterProvider:
    def __init__(self):
        self.settings = get_settings()

    def generate(self, prompt: str, system: str) -> GenerationResult:
        if not self.settings.openrouter_api_key:
            raise ProviderConfigurationError("OPENROUTER_API_KEY is not configured")
        request = {
            "model": self.settings.openrouter_model,
            "temperature": self.settings.generation_temperature,
            "max_tokens": self.settings.generation_max_tokens,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
        }
        if not getattr(self.settings, "openrouter_reasoning_enabled", False):
            request["reasoning"] = {"enabled": False}
        try:
            response = httpx.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={"Authorization": f"Bearer {self.settings.openrouter_api_key}"},
                json=request,
                timeout=60,
            )
            response.raise_for_status()
            data = response.json()
            choice = data["choices"][0]
            text = _content_text(choice["message"].get("content"))
            if not text:
                if choice.get("finish_reason") == "length":
                    raise ProviderError(
                        "OpenRouter reached the output token limit before returning an answer"
                    )
                raise ProviderError("OpenRouter returned no answer content")
            usage = data.get("usage", {})
            return GenerationResult(
                text,
                data.get("model", self.settings.openrouter_model),
                usage if isinstance(usage, dict) else {},
            )
        except ProviderError:
            raise
        except httpx.TimeoutException:
            raise ProviderError("OpenRouter request timed out") from None
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 429:
                raise ProviderError(_rate_limit_error(exc.response, self.settings.openrouter_api_key)) from None
            raise ProviderError(f"OpenRouter returned HTTP {exc.response.status_code}") from None
        except httpx.HTTPError:
            raise ProviderError("OpenRouter connection failed") from None
        except (KeyError, IndexError, TypeError, ValueError):
            raise ProviderError("OpenRouter returned an invalid response") from None


def _content_text(content: object) -> str:
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        return "".join(
            part.get("text", "")
            for part in content
            if isinstance(part, dict) and isinstance(part.get("text"), str)
        ).strip()
    return ""


def _rate_limit_error(response: httpx.Response, api_key: str | None) -> str:
    """Keep safe provider diagnostics while preventing credential echo in error bodies."""
    details = ["OpenRouter returned HTTP 429"]
    try:
        error = response.json().get("error", {})
    except (ValueError, AttributeError):
        error = {}
    if isinstance(error, dict):
        for field in ("code",):
            value = error.get(field)
            if isinstance(value, str) and value.strip():
                details.append(value.strip()[:120])
        message = error.get("message")
        if isinstance(message, str) and message.strip():
            safe_message = " ".join(message.split())
            if api_key:
                safe_message = safe_message.replace(api_key, "[redacted]")
            details.append(safe_message[:240])
    retry_after = response.headers.get("Retry-After")
    if retry_after:
        details.append(f"Retry-After: {retry_after[:80]}")
    return ": ".join(details)
