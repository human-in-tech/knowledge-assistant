from functools import lru_cache

from app.core.config import get_settings


@lru_cache(maxsize=2)
def _load_model(model_name: str, revision: str | None = None):
    from sentence_transformers import SentenceTransformer

    if revision:
        return SentenceTransformer(model_name, revision=revision)
    return SentenceTransformer(model_name)


class SentenceTransformerEmbeddings:
    def __init__(self, model_name: str | None = None):
        settings = get_settings()
        self.model_name = model_name or settings.embedding_model
        self.revision = settings.embedding_model_revision

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors = _load_model(self.model_name, self.revision).encode(
            texts, normalize_embeddings=True
        )
        return vectors.tolist()

    def index_identity(self) -> dict[str, str | None]:
        model = _load_model(self.model_name, self.revision)
        revision = self.revision
        if revision is None:
            transformer = model[0]
            auto_model = getattr(transformer, "auto_model", None)
            revision = getattr(getattr(auto_model, "config", None), "_commit_hash", None)
        return {"model": self.model_name, "revision": revision or None}
