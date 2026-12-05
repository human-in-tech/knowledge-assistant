import httpx

from app.core.config import get_settings
from app.generation.providers.base import (
    GenerationResult,
    ProviderConfigurationError,
    ProviderError,
)


class GeminiProvider:
    def __init__(self):
        self.settings = get_settings()

    def generate(self, prompt: str, system: str) -> GenerationResult:
        if not self.settings.gemini_api_key:
            raise ProviderConfigurationError("GEMINI_API_KEY is not configured")
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.settings.gemini_model}:generateContent"
        )
        try:
            response = httpx.post(
                url,
                headers={"x-goog-api-key": self.settings.gemini_api_key},
                json={
                    "systemInstruction": {"parts": [{"text": system}]},
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {
                        "temperature": self.settings.generation_temperature,
                        "maxOutputTokens": self.settings.generation_max_tokens,
                    },
                },
                timeout=60,
            )
            response.raise_for_status()
            data = response.json()
            text = "".join(
                part.get("text", "")
                for part in data["candidates"][0]["content"]["parts"]
                if isinstance(part, dict)
            )
            if not text.strip():
                raise ValueError("Provider returned empty answer content")
            usage = data.get("usageMetadata", {})
            return GenerationResult(
                text.strip(), self.settings.gemini_model, usage if isinstance(usage, dict) else {}
            )
        except ProviderError:
            raise
        except httpx.TimeoutException:
            raise ProviderError("Gemini request timed out") from None
        except httpx.HTTPStatusError as exc:
            raise ProviderError(f"Gemini returned HTTP {exc.response.status_code}") from None
        except httpx.HTTPError:
            raise ProviderError("Gemini connection failed") from None
        except (KeyError, IndexError, TypeError, ValueError):
            raise ProviderError("Gemini returned an invalid response") from None
