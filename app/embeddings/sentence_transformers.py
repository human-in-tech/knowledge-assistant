from functools import lru_cache

from app.core.config import get_settings


@lru_cache(maxsize=2)
def _load_model(model_name: str):
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(model_name)


class SentenceTransformerEmbeddings:
    def __init__(self, model_name: str | None = None):
        self.model_name = model_name or get_settings().embedding_model

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors = _load_model(self.model_name).encode(texts, normalize_embeddings=True)
        return vectors.tolist()
