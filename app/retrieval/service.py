import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.embeddings.indexing import ensure_index_compatible
from app.embeddings.sentence_transformers import SentenceTransformerEmbeddings
from app.storage.models import Document, DocumentChunk

_TERM_PATTERN = re.compile(r"[a-z0-9]+")
_QUERY_SPLIT_PATTERN = re.compile(
    r"[?.!;]|\b(?:and|also|while|whereas|versus|compared with|before)\b",
    re.IGNORECASE,
)
_TERM_SYNONYMS = {
    "early": "before",
    "escalated": "escalate",
    "escalation": "escalate",
    "escalations": "escalate",
    "immediately": "immediate",
    "issue": "incident",
    "incidents": "incident",
    "submitted": "submit",
    "submits": "submit",
    "urgent": "immediate",
}
_STOP_WORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "at",
        "do",
        "does",
        "did",
        "for",
        "from",
        "have",
        "how",
        "i",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "pbc",
        "period",
        "policy",
        "protection",
        "standard",
        "exact",
        "term",
        "should",
        "the",
        "to",
        "what",
        "when",
        "where",
        "which",
        "who",
        "with",
    }
)


@dataclass
class RetrievedChunk:
    chunk_id: str
    document_id: str
    document_name: str
    source_uri: str
    page_number: int | None
    content: str
    score: float


def query_term_coverage(query: str, content: str) -> float:
    """Return the share of meaningful query terms present in a candidate chunk."""
    query_terms = _meaningful_terms(query)
    if not query_terms:
        return 1.0
    return len(query_terms & _meaningful_terms(content)) / len(query_terms)


def _meaningful_terms(text: str) -> set[str]:
    terms = set()
    for match in _TERM_PATTERN.finditer(text.casefold()):
        token = match.group()
        normalized = _stem_term(token)
        if token in _STOP_WORDS or normalized in _STOP_WORDS:
            continue
        terms.add(normalized)
    return terms


def _stem_term(token: str) -> str:
    if token in _TERM_SYNONYMS:
        return _TERM_SYNONYMS[token]
    if token in {"payment", "payments", "payable"}:
        return "pay"
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if token.endswith(("ches", "shes", "xes", "zes", "sses")):
        return token[:-2]
    if len(token) > 4 and token.endswith("ing"):
        return token[:-3]
    if len(token) > 3 and token.endswith("ed"):
        return token[:-2]
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def query_variants(query: str) -> list[str]:
    """Return the full question and useful clauses for multi-fact retrieval."""
    variants = [query.strip()]
    seen = {" ".join(_TERM_PATTERN.findall(query.casefold()))}
    for part in _QUERY_SPLIT_PATTERN.split(query):
        candidate = part.strip(" \t\r\n,:")
        normalized = " ".join(_TERM_PATTERN.findall(candidate.casefold()))
        if len(_meaningful_terms(candidate)) < 3 or normalized in seen:
            continue
        seen.add(normalized)
        variants.append(candidate)
    return variants


class RetrievalService:
    def __init__(self, embedder=None):
        self.embedder = embedder or SentenceTransformerEmbeddings()
        self.settings = get_settings()

    def retrieve(
        self,
        session: Session,
        query: str,
        top_k: int | None = None,
        document_ids: list[str] | None = None,
    ) -> list[RetrievedChunk]:
        if not query.strip():
            raise ValueError("Query must contain non-whitespace characters")
        if document_ids == []:
            return []
        variants = query_variants(query)
        vectors = self.embedder.embed(variants)
        if len(vectors) != len(variants):
            raise RuntimeError("Embedding provider returned an unexpected number of query vectors")
        if any(len(vector) != self.settings.embedding_dimensions for vector in vectors):
            raise RuntimeError(
                "Embedding provider returned a query vector with an unexpected dimension"
            )
        ensure_index_compatible(session, self.embedder, self.settings, document_ids)
        requested_top_k = self.settings.top_k if top_k is None else top_k
        candidate_limit = requested_top_k * getattr(
            self.settings, "retrieval_candidate_multiplier", 1
        )
        minimum_coverage = getattr(self.settings, "min_query_term_coverage", 0.0)
        fused: dict[str, dict] = {}
        normalized_query = " ".join(query.casefold().split())

        for variant, vector in zip(variants, vectors, strict=True):
            distance = DocumentChunk.embedding.cosine_distance(vector)
            statement = (
                select(DocumentChunk, Document, (1 - distance).label("score"))
                .join(Document)
                .order_by(distance)
                .limit(candidate_limit)
            )
            if document_ids is not None:
                statement = statement.where(Document.id.in_(document_ids))
            rows = session.execute(statement).all()
            variant_is_full_query = " ".join(variant.casefold().split()) == normalized_query
            coverage_floor = (
                minimum_coverage
                if variant_is_full_query
                else min(minimum_coverage, 0.3)
            )

            for rank, (chunk, document, score) in enumerate(rows, start=1):
                semantic_score = float(score)
                if semantic_score < self.settings.similarity_threshold:
                    continue
                if query_term_coverage(variant, chunk.content) < coverage_floor:
                    continue

                entry = fused.setdefault(
                    chunk.id,
                    {
                        "chunk": chunk,
                        "document": document,
                        "score": semantic_score,
                        "fusion_score": 0.0,
                    },
                )
                entry["score"] = max(entry["score"], semantic_score)
                entry["fusion_score"] += 1 / (60 + rank)

        ranked = sorted(
            fused.values(),
            key=lambda item: (
                -item["fusion_score"],
                -item["score"],
                item["document"].filename.casefold(),
                str(item["chunk"].id),
            ),
        )
        return [
            RetrievedChunk(
                chunk_id=item["chunk"].id,
                document_id=item["document"].id,
                document_name=item["document"].filename,
                source_uri=item["document"].source_uri,
                page_number=item["chunk"].page_number,
                content=item["chunk"].content,
                score=round(item["score"], 4),
            )
            for item in ranked[:requested_top_k]
        ]
