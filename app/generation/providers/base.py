from dataclasses import dataclass
from typing import Protocol


@dataclass
class GenerationResult:
    text: str
    model: str
    usage: dict


class ProviderConfigurationError(RuntimeError):
    """Raised when a provider cannot run because required configuration is missing."""


class ProviderError(Exception):
    """Raised when a provider request fails or returns an invalid response."""


class GenerationProvider(Protocol):
    def generate(self, prompt: str, system: str) -> GenerationResult: ...
