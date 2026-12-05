# ADR 0002: Local embeddings and vector-first retrieval

- **Status:** Accepted
- **Date:** 2026-11-15

## Context

The retrieval implementation should be reproducible locally, independent from answer generation, and judged against mock documents without assuming a specific business domain.

## Decision

Start with Sentence Transformers for document and query embeddings, using one configured model consistently. Use pgvector cosine similarity for initial retrieval. Keep embedding and retrieval interfaces replaceable. Add keyword or hybrid retrieval only after evaluation demonstrates a need.

## Consequences

The first model download requires network access and local compute. Model name and vector dimensions are configuration concerns; changing models requires re-embedding the corpus. Initial relevance thresholds must be tuned against a labeled corpus rather than assumed universal.
