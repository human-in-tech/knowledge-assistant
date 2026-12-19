# Code Review Report — 2026-12-06

> **Historical review snapshot.** Findings describe the code as reviewed on 2026-12-06 and are not a current assessment. The consultancy metrics below use the previous 15-document corpus, not the current Fablepoint demo. See the [current project evaluation guide](../project-evaluation-guide.md) for current scope and navigation.

## Executive Summary

This review covers the current working tree of the Enterprise GenAI Knowledge Assistant. It is a Python modular monolith with FastAPI, Streamlit, PostgreSQL/pgvector, synchronous document ingestion, retrieval and generation services, and separate evaluation scripts. The boundaries are generally understandable and the existing tests exercise important domain behavior. The most important follow-ups concern webpage ingestion safety, cleanup consistency after document deletion, configuration defaults for the Compose API service, and list endpoint query growth.

The repository is explicitly a local MVP. Authentication, document permissions, migrations, background jobs, and production deployment are documented as later work; this report treats those as constraints unless the implementation claims a stronger guarantee.

### Findings at a Glance

| ID | Severity | Finding |
|---|---|---|
| F1 | High | Web ingestion can reach a private address after its DNS check due to a second resolution |
| F2 | Medium | Web ingestion reads an unbounded response body into memory |
| F3 | Medium | Document deletion can commit successfully, then fail while leaving the upload behind |
| F4 | Medium | Listing documents loads each document's chunks separately |
| F5 | Medium | An invalid LLM provider setting silently selects OpenRouter |
| F6 | Medium | The Compose API service's default database URL points to itself, not the database service |
| F7 | Low | Duplicate-content uploads return an existing record with an unconditional `201 Created` |
| F8 | Low | API response contracts are represented by unused or manually assembled shapes |
| F9 | Low | The tracked generated package metadata duplicates `pyproject.toml` |
| F10 | Low | Python-version and retrieval terminology differ across the project specification and implementation records |

Severity reflects the current local-MVP context. High means a material security or reliability concern if the API is reachable by untrusted callers; Medium means a user-visible failure or scaling risk; Low means maintainability, contract, or documentation drift.

## Findings

### F1 — High: The webpage DNS check does not bind the checked address to the HTTP connection

**Evidence:** `app/ingestion/loaders.py:61-79` resolves the hostname and rejects non-public addresses, then calls `httpx.get(url, ...)` using the hostname. The HTTP client resolves that hostname again when opening the connection.

**Impact:** A hostname can return a public address during validation and a private or link-local address during the later connection (DNS rebinding / time-of-check-to-time-of-use). Redirects are disabled, which is useful, but it does not close this gap. If an untrusted caller can reach the ingestion endpoint, the fetch can potentially access internal services.

**Recommendation:** Make the connection use the address that passed validation while preserving the intended Host header and TLS server name, or use a client/egress policy that enforces public-address resolution at connection time. Keep redirect targets subject to the same policy if redirect support is added.

### F2 — Medium: Webpage bodies have no size limit

**Evidence:** The upload limit is enforced for files in `app/ingestion/service.py:37-42`. Webpage ingestion instead calls `httpx.get` in `app/ingestion/loaders.py:73-80` and parses the complete response body at line 80, with no response-size cap.

**Impact:** A public URL can return a very large document and consume excessive memory during fetch and HTML parsing. The configured `MAX_UPLOAD_BYTES` does not protect this route.

**Recommendation:** Add a maximum downloaded-byte limit and enforce it while streaming the response, before parsing. Reject oversized responses with a clear client error.

### F3 — Medium: Document deletion commits before upload cleanup and can report failure after deleting the record

**Evidence:** `app/api/routes.py:90-100` deletes and commits the database row at lines 96-97, then unlinks the source file at lines 98-99. The unlink is not caught or retried.

**Impact:** If the file is locked or filesystem cleanup fails, the endpoint returns an error even though the database record and chunks are already deleted. The caller cannot retry cleanup through the document API, and the orphaned upload can persist indefinitely.

**Recommendation:** Make filesystem cleanup failure observable and recoverable. For this local application, at minimum return a result that accurately reports the committed deletion and log the orphan path; a cleanup queue or startup reconciliation can be considered if the service grows.

### F4 — Medium: The document list performs one chunk-count query per document

**Evidence:** `app/api/routes.py:66-69` loads all documents and calls `document_response` for each. `document_response` computes `len(doc.chunks)` at `app/api/routes.py:152-160`; the relationship is lazy by default in `app/storage/models.py:25-27`.

**Impact:** Listing N documents can issue N additional chunk queries. The endpoint's database work grows linearly with document count and may become noticeably slow as the index grows.

**Recommendation:** Fetch chunk counts in the listing query (or eagerly load an aggregate) and reserve chunk loading for the single-document detail route.

### F5 — Medium: Unrecognized provider names silently fall back to OpenRouter

**Evidence:** `app/core/config.py:23-28` accepts `llm_provider` as an unrestricted string. `app/generation/service.py:22-25` chooses Gemini only for the literal `gemini` and routes every other value to OpenRouter.

**Impact:** A misspelling or unsupported provider setting does not fail at startup; it can instead send prompts to OpenRouter and fail later due to a missing key or unexpected cost/provider use.

**Recommendation:** Validate the setting against the supported provider names and fail clearly on an unknown value.

### F6 — Medium: The default Compose API configuration cannot reach the Compose database

**Evidence:** `.env.example:1` sets the database host to `localhost`. In Compose, the API runs in its own container (`docker-compose.yml:17-26`), where `localhost` refers to that API container; the database service is named `db` at `docker-compose.yml:1-16`.

**Impact:** Starting the `api` service with a `.env` copied directly from the example will not connect to the Compose database. The README's quick-start avoids this by starting only `db` and running Uvicorn on the host, but the provided Compose API service has a conflicting default.

**Recommendation:** Document separate host and Compose database URLs or provide a Compose-specific override using `db` as the hostname.

### F7 — Low: Duplicate-content uploads are reported as newly created

**Evidence:** `app/api/routes.py:36-48` always declares and returns `201`. The ingestion path can return the existing document when its content hash matches (`app/ingestion/service.py:129-132`).

**Impact:** Clients receive `201 Created` even when no new document was created and the returned document may have a different filename/source than the submitted upload. This makes retries and UI messaging ambiguous.

**Recommendation:** Distinguish newly indexed content from an existing duplicate and return a response/status that communicates that outcome.

### F8 — Low: Response schemas are not consistently used as API contracts

**Evidence:** `app/api/schemas.py:30-36` defines `DocumentSummary`, but routes return plain dictionaries assembled in `app/api/routes.py:48`, `69`, `77-87`, `118`, `149`, and `152-161`. There are no response models attached to these endpoints.

**Impact:** FastAPI's OpenAPI output and runtime response validation do not describe or enforce most response shapes. The manual document summary shape can drift from the unused schema, and the query response has no corresponding typed contract.

**Recommendation:** Either apply response models to the routes and define the query response shape, or remove the unused schema and document that response validation is intentionally informal for this prototype.

### F9 — Low: Generated package metadata duplicates the declared project configuration

**Evidence:** `enterprise_knowledge_assistant.egg-info/PKG-INFO` repeats package metadata and dependency declarations already maintained in `pyproject.toml`.

**Impact:** The generated file is a second source that can drift and creates noisy diffs when package metadata is regenerated. In the current working tree, its change is line-ending-only.

**Recommendation:** Avoid tracking generated egg-info unless there is a specific packaging workflow that requires it; regenerate it from `pyproject.toml` when building/installing.

### F10 — Low: Project documentation disagrees on Python minimum and retrieval terminology

**Evidence:** `project specification.md.txt:302` says Python 3.12+, while `pyproject.toml:8` and `README.md:7` support Python 3.11+. ADR 0002 says to add keyword or hybrid retrieval only after evaluation (`docs/decisions/0002-embeddings-and-retrieval.md:12`); ADR 0004 calls the current semantic retrieval plus query-term filter a “hybrid evidence filter” (`docs/decisions/0004-hybrid-evidence-filter.md:12,18`).

**Impact:** Contributors may not know which Python version is the supported minimum or whether the current lexical evidence filter counts as the roadmap's future hybrid retrieval. The implementation and README describe semantic query expansion plus term filtering, not a separate keyword retrieval channel.

**Recommendation:** Mark the specification's Python version as a historical target or align it with packaging metadata, and use a consistent name for the current filter versus any future semantic-plus-keyword retrieval stage.

## Architecture Assessment

### What is working well

- The modular-monolith structure is proportionate to the local MVP: API routes, ingestion, retrieval, generation, and provider adapters are separated without introducing premature distributed components.
- The embedding and generation providers have small interfaces, and the retrieval and generation layers can be replaced with test doubles.
- Re-indexing prepares extraction and embeddings before deleting old chunks, then performs the replacement in one database transaction (`app/ingestion/service.py:71-123`).
- Citation IDs are restricted to chunks returned by retrieval (`app/generation/service.py:30-55`, `app/rag/pipeline.py:31-63`). The code verifies reference identity, not semantic entailment; the documentation correctly leaves semantic support for human review.
- The tests cover loaders, ingestion rollback/re-indexing, request validation, provider errors, citation reference behavior, evaluation metrics, and database integration (when a test database is configured).

### Architectural constraints to track

- The application is synchronous through ingestion and RAG, as documented. Slow model calls and extraction occupy request workers; that is acceptable for the stated local scale but limits concurrent use.
- `app/storage/database.py:16-22` uses `Base.metadata.create_all` rather than schema migrations. Existing databases will not be upgraded when models change; migrations are explicitly listed as later deployment work in the project specification.
- Embedding model identity is not stored with indexed chunks, although the specification asks to record the model and version (`project specification.md.txt:349`). Current README guidance requires a full re-index when dimensions/model change, but the database cannot itself verify corpus/model consistency.
- The API has no authentication or document-level access control. This is a documented MVP boundary; the service should remain local/trusted until those controls exist.

## Redundancies and Consistency Inventory

- **Generated metadata duplication:** `enterprise_knowledge_assistant.egg-info/PKG-INFO` duplicates `pyproject.toml` dependency and package metadata (F9).
- **Response-shape duplication:** `DocumentSummary` is declared but not used, while route helpers assemble matching response fields manually (F8).
- **Documentation overlap:** README, architecture overview, ADRs, and the long project specification all describe architecture and scope. This is useful for onboarding, but version-specific decisions should live in the ADRs and the README should remain the current user-facing contract.
- **Terminology drift:** “hybrid retrieval” in the roadmap and “hybrid evidence filter” in ADR 0004 can describe different architectures (F10). Keep semantic query expansion/term filtering distinct from a future lexical retrieval channel.
- **Environment drift:** `.env.example` is suitable for a host-run API but not for the API container in the included Compose file (F6).

## Tests and Evaluation Evidence

No tests, lint checks, or provider/database integrations were run for this review. Test files and saved evaluation artifacts were inspected as requested.

- The earlier 60-case consultancy baseline (`evaluation/reports/consultancy-retrieval-baseline-2026-11-27.json`) reports evidence recall **0.759**, MRR **0.821**, and unsupported retrieval **0.167**; all three configured acceptance gates fail.
- The latest saved anchor-fixes comparison (`evaluation/reports/consultancy-retrieval-anchor-fixes-2026-12-05.json`, k=5, 60 cases, 15 documents) reports evidence recall **1.000**, MRR **0.920**, and unsupported retrieval **0.000**. Recall and unsupported retrieval pass, but MRR remains below the configured **1.00** gate, so the saved acceptance result is still false.
- The small earlier synthetic baseline (`evaluation/reports/retrieval-baseline-2026-11-26.json`) passes all gates with only eight cases (six answerable and two unsupported). It is weaker evidence of generalization than the 60-case consultancy set.
- The saved end-to-end consultancy baseline reports abstention accuracy **0.667** and answerable citation coverage **0.648**, while citation references are valid at **1.000**. This supports the distinction between reference validation and answer quality.
- The human-review checklist explicitly describes the same-model judge output as diagnostic and notes that some provider-original text was not retained. Treat judge scores as triage evidence, not ground truth.
- Existing evaluation artifacts use synthetic corpora and fixed snapshots. They show useful regression direction but do not establish quality on real organizational documents.

## Working-Tree Notes

The working tree contains uncommitted changes in `.vscode/settings.json`, generated egg-info, the project specification, and multiple evaluation reports/checkpoints. Comparing while ignoring line endings shows no content-level differences in those modified tracked files; the observed changes are line-ending normalization. This report treats the current working tree as its baseline and does not modify or interpret those formatting-only edits as application behavior changes.
