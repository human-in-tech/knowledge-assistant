# ADR 0001: Local modular monolith and PostgreSQL + pgvector

- **Status:** Accepted
- **Date:** 2026-11-15

## Context

The project is a learning-oriented local prototype that should preserve a credible path to an enterprise knowledge repository without introducing distributed infrastructure prematurely.

## Decision

Use a Python modular monolith, FastAPI, PostgreSQL + pgvector for document metadata, chunks, and vectors, and local filesystem storage for uploaded source files. Keep ingestion, embedding, retrieval, generation, and API responsibilities in separate modules.

## Consequences

The local setup requires Docker Compose and a running PostgreSQL service. A single relational/vector store keeps metadata and embeddings associated. Local uploads are suitable for development and can later move behind an object-storage abstraction.
