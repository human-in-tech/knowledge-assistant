# ADR 0004: Semantic retrieval with query-term evidence filtering

- **Status:** Accepted
- **Date:** 2026-11-26

## Context

The first synthetic retrieval baseline returned five of six supported facts but also returned chunks for both unsupported questions. A single cosine-similarity cutoff could not separate the two cases: the supported safety question scored 0.2205, while unsupported entity-based questions scored 0.3047 and 0.4160.

## Decision

Retrieve a bounded set of semantic candidates, admit candidates above a lower semantic threshold, and require coverage of a configurable share of meaningful query terms in the chunk. Normalize simple English suffixes to align common forms such as `opens`/`open` and `mailed`/`mail`.

The default configuration is a cosine similarity of 0.20, a candidate multiplier of 4, and query-term coverage of 0.60. Keep the evaluation gates at Recall@5 at least 0.90, MRR at least 1.0, and unsupported retrieval at most 0.10.

## Consequences

This hybrid evidence filter improves precision on the synthetic corpus without adding another model or external service. It can reject valid paraphrases with little literal term overlap, so the values remain configuration and evaluation concerns rather than universal production defaults. Larger, representative evaluation data is required before broadening the corpus or changing the filter.
