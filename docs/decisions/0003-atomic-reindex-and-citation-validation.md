# ADR 0003: Atomic re-indexing and strict citation validation

- **Status:** Accepted
- **Date:** 2026-11-25

## Context

The local MVP needs to refresh a stored document without losing a working index when extraction or embedding fails. Answers also need citations that can be traced to evidence actually returned by retrieval.

## Decision

- Add a synchronous `POST /documents/{document_id}/reindex` operation that reuses the stored upload or refetches the stored webpage URL.
- Keep the existing document ID and commit new content metadata and chunks in one database transaction after extraction and embedding succeed.
- Reject a refresh if its content hash belongs to another document; leave the existing index unchanged.
- Accept only citations whose chunk IDs belong to the current retrieval result. If the model produces no valid citation, abstain rather than assigning citations automatically.
- Keep the current embedding model and vector dimensions as a corpus-wide configuration; changing either requires a separate full-corpus rebuild.

## Consequences

Re-indexing can be retried without deleting the current document first. A missing upload file, unavailable webpage, embedding failure, or duplicate-content conflict does not replace the last successful index. Citation reference checks are deterministic, while semantic support still needs human review.
