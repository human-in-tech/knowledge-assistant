# Source and Local-Security Implementation Review

**Date:** 2026-12-06  
**Scope:** Single-user local demo; folder import approved; multi-user roles deferred  
**Status:** Historical implementation review; verification reflects the dated snapshot below.

> **Corpus note:** The 21/60 checkpoint and 15-file consultancy references in this report belong to the previous evaluation corpus. They are not results for the current 12-document Fablepoint demo.

## Alignment with the original project phases

This work implements focused follow-ups in Phases 1, 2, 5, and 8 of the original specification.
The folder importer is an approved addition to the existing Phase 1 formats. It does not change the
project's local single-user boundary. Phases 6 and 7 remain paused at the saved **21/60** evaluation
checkpoint; no answer-quality gate was set. Phase 9 production work remains deferred.

## Review findings addressed

| Review item | Implementation | Evidence |
|---|---|---|
| F1 — DNS rebinding | Resolve all addresses, reject non-public answers, connect to the checked IP, preserve Host/SNI, disable redirects and environment proxies. | Webpage loader tests cover IPv4/IPv6, mixed/private results, and pinned connection target. |
| F2 — Unbounded page response | Stream raw response bytes under `MAX_WEBPAGE_BYTES`; require HTML and identity encoding. | Loader tests cover streamed and declared size limits, unsupported content type, and network errors. |
| F3 — Inconsistent delete cleanup | Delete API reports pending cleanup; startup reconciliation only removes old managed UUID-named uploads after a one-hour grace period. | Service and API unit tests cover managed-file selection and cleanup failure reporting. |
| F4 — Per-document chunk queries | Aggregate chunk counts in the document-list query. | Code inspection and API contract suite; no database query-plan benchmark was run. |
| F5 — Unknown provider fallback | Validate `LLM_PROVIDER` against OpenRouter and Gemini during settings validation. | Configuration tests cover normalization and invalid values. |
| F6 — Compose database URL and exposure | API container uses `db`; host ports bind to `127.0.0.1`. Host PostgreSQL is published at `5433` because Windows would not bind loopback `5432`. | `docker compose config --quiet` passed; Docker reports the database healthy on `127.0.0.1:5433`. |
| F7 — Duplicate upload status | Ingestion returns whether the record was newly created; duplicate API responses use HTTP 200 and the UI explains the existing-record result. | API contract test covers the duplicate response. |
| F8 — Response contracts | Added explicit health, document, query, ingestion, and deletion response models. | OpenAPI/API unit checks and Python compilation passed. |

## Folder import

`app.ingestion.import_directory` provides a dry-run JSON manifest and explicit `--apply` mode. It
supports only PDF, DOCX, TXT, and Markdown, caps batch size and per-file bytes, skips hidden paths
and symlinks, and records duplicates or isolated per-file failures. It records a relative
`local-folder://` source URI; the indexed copy remains available for re-indexing.

The synthetic corpus dry run accepted all 15 files: five PDFs, five Markdown files, and five text
files. See [the source-ingestion report](source-ingestion-report-2026-12-06.md). This was an
eligibility dry run; it did not parse, embed, or write the corpus.

## Index provenance and compatibility

New and re-indexed records save embedding model/revision, dimensions, and chunk size/overlap in the
existing document metadata column. A known mismatch blocks retrieval with HTTP 409 and an explicit
full-corpus re-index instruction. Old records with no metadata remain usable and produce a warning;
their historical configuration cannot be verified. A change in vector dimension requires a
compatible pgvector schema rebuild and original-source re-ingestion, since this local project does
not have database migrations.

## Verification

- `python3 -m compileall -q app tests` passed.
- `git diff --check` passed for the implementation, tests, README, Compose file, and phase plan.
- Non-database suite: **76 passed, 1 skipped, 2 integration tests deselected**.
- `docker compose config --quiet` passed after the loopback port adjustment. PostgreSQL is healthy
  and published as `127.0.0.1:5433->5432`.
- A Streamlit availability test once hit its existing three-second timeout; it passed in isolation
  and in the final non-database suite.
- PostgreSQL integration tests passed: **2 existing integration tests** and **1 folder-import
  integration test**. They use unique temporary schemas and drop them after the run. The folder test
  confirmed first-run indexing, duplicate-only repeat import, query retrieval, and re-indexing.
- The folder integration test took **21 minutes**, which is unexpectedly slow; a direct host-side
  IPv4 `SELECT 1` probe completed successfully. The host `.env` now uses explicit `127.0.0.1` to
  match the Compose bind. A focused follow-up is recorded below.
- No OpenRouter/Gemini calls were made and the paused 60-case evaluation was not resumed.

## Integration runtime follow-up — 2026-12-15

- Confirmed Compose maps host `127.0.0.1:5433` to PostgreSQL's container port `5432`; the user-facing
  host test URL therefore uses port 5433. PostgreSQL was healthy, and `vector` was already installed.
- Re-ran only the folder-import integration test, which creates and drops its own UUID-named schema.
  With `127.0.0.1:5433` and a 5-second connection timeout, it passed in **4.13 seconds**; setup took
  **0.18 seconds** and the test body **0.20 seconds**. With `localhost:5433` and the same timeout, it
  passed in **5.47 seconds**; setup took **5.19 seconds** and the body **0.12 seconds**.
- This comparison shows the import/query/re-index work itself is fast and the measurable extra time
  is in connection/setup when using `localhost`. The 21-minute run was not reproduced, and the exact
  cause of that outlier is unconfirmed; the timings are consistent with a hostname/address-selection
  delay but no packet-level diagnosis was performed.
- Added a 5-second default PostgreSQL connection timeout to the integration fixture, preserving any
  timeout explicitly set in `TEST_DATABASE_URL`. Updated the development instructions to prefer the
  Compose host's explicit IPv4 address. This bounds connection establishment only; it does not set
  a timeout on SQL statements.
- Post-change validation first caught an integer-versus-string URL option error before any database
  connection; after correcting it, the same localhost test with no timeout in its URL passed. Setup
  took **5.18 seconds**, the test body **0.13 seconds**, and teardown **0.03 seconds**.
- The checks used only temporary test schemas and automatic cleanup; no existing document tables,
  stored records, application API, or model provider were used. The broader integration suite and
  paused evaluation were not run.

## Remaining boundaries and decisions

- Local demo only: no authentication, multi-user roles, or document permissions.
- Legacy records remain queryable until re-indexed, with provenance explicitly unverified.
- The prompt regression test verifies instructions and citation wiring; it does not prove model
  behavior. Resume the paused evaluation and human review before setting an answer-quality gate.
- No real or confidential documents, cloud connector, new format, crawler, or network exposure was
  added. Those still require separate user decisions.
