# Next Phases: Data Sources and Security Controls

**Status:** Historical local-only plan; superseded by `docs/public-demo-mode.md` on 2026-12-19  
**Scope:** Polished, single-user local demo  
**Execution:** Sequential LLM tasks with review checkpoints; no parallel implementation

> This document records the earlier local-only scope. The user later approved a public, read-only
> demo using a separate synthetic corpus and database; use `docs/public-demo-mode.md` for the
> current mode and corpus decisions. Historical phase analysis below is retained for context.

**User decisions recorded 2026-12-06:** local-folder import is the intended source expansion;
multi-user roles are not in scope.

## Current state and boundaries

The end-to-end evaluation is paused at **21/60** cases. Its checkpoint is preserved at
`evaluation/reports/consultancy-end-to-end-free-after-review-2026-12-05.json.checkpoint.json`;
the local API is stopped. The partial results are diagnostic only. Resume that evaluation later
from the checkpoint; do not use its partial metrics to set the answer-quality gate.

The app currently ingests PDF, DOCX, TXT, and Markdown files plus one webpage URL at a time. It
stores source type, URI, content hash, and uploaded-file path, and supports atomic re-indexing.
The approved synthetic corpus has 15 files: five searchable PDFs, five Markdown files, and five
text files. CSV/JSON, multi-page crawling, production deployment, and real SaaS connectors were
previously deferred. Keep those limits unless the user changes scope.

The latest code review is `docs/reviews/code-review-2026-12-06.md`. Its highest-priority source
risks are a DNS check that is not bound to the eventual webpage connection (F1, High) and an
unbounded webpage response body (F2, Medium). It also identifies deletion cleanup inconsistency
(F3), a per-document chunk-count query in the list endpoint (F4), silent fallback for an invalid
LLM provider name (F5), and a Compose database URL mismatch (F6). Lower-priority findings cover
duplicate-upload status and API response contracts (F7–F8).

## Alignment with the original roadmap

The original roadmap is in `project specification.md.txt`, Phases 0–9. The table below separates
what is implemented from what has actually passed its acceptance evidence:

| Original phase | Current status | Plan relationship |
|---|---|---|
| 0 — setup and architecture | Complete for the local demo: Python app, FastAPI, Compose/PostgreSQL + pgvector, configuration, logging, and documentation exist. | No foundation rewrite. Fix only the Compose connection/binding issues below. |
| 1 — document ingestion | Core formats and single-page web ingestion are implemented; safety and source-lifecycle gaps remain. | Harden the existing source boundary before adding another source. |
| 2 — chunking and indexing | Chunking, embeddings, pgvector, delete, and re-index flows exist. The configured embedding model identity/revision is not recorded with the indexed corpus. | Add indexing provenance and consistency checks as part of data-source work. |
| 3 — retrieval | Implemented and evaluated on the synthetic corpus. Latest full retrieval report has Recall@5 1.00 and unsupported retrieval 0.00, but MRR 0.920 misses the configured 1.00 target. | Do not claim retrieval acceptance is fully met. Keep the evaluation checkpoint. |
| 4 — RAG generation | Provider abstraction, grounded prompts, citation validation, and abstention exist. The new end-to-end run still shows a citation-related abstention in D08. | Preserve fail-closed citations; use the completed baseline and human review before changing answer behavior. |
| 5 — API and UI | FastAPI and Streamlit workflows exist. Some response contracts, duplicate outcomes, cleanup, and list-query behavior need refinement. | Include only these source-lifecycle fixes; avoid an unrelated UI rewrite. |
| 6 — evaluation and QA | Dataset and runners exist; the current same-model run is paused at 21/60. | Explicitly paused by the user; not complete and not a quality gate. |
| 7 — retrieval/generation improvements | Retrieval tuning improved the synthetic metrics, but MRR still misses its configured gate and generation evaluation is partial. There is no separate keyword-search channel, reranker, or prompt-versioning workflow yet; query expansion/RRF plus term filtering are not being labeled as those features. | Also paused. This plan does not mark Phase 7 complete. |
| 8 — guardrails, security, observability | Prompt-injection handling, citation checks, and structured logs exist; webpage safety issues remain. Authentication, roles, and document permissions are not implemented. | Implement the local-demo security subset. Full user/role/ACL controls remain deferred under the approved single-user scope. |
| 9 — deployment and operations | Production deployment, migrations, backups, and operational hardening are not complete. | Remains out of scope for the polished local demo. |

The original workflow says to complete a phase before starting the next. Pausing Phases 6–7 and
moving to source/security work is therefore a deliberate reprioritization requested by the user,
not evidence that those phases passed. Work below should stay inside the local MVP and should not
be described as production-secure or enterprise access-controlled.

## Recommended scope decisions

| Decision | Recommended default | User input needed when |
|---|---|---|
| Next source capability | Harden the existing PDF/DOCX/TXT/Markdown and single-page URL paths, then add the approved local-folder batch importer. | A cloud connector or new format still needs a named target and separate approval. |
| Network boundary | Keep the demo local-only, with host ports bound to loopback. Do not add multi-user roles. | Anyone other than the local user needs network access; then agree on a single-user authentication method before exposing the API. |
| Document content | Validate with the existing synthetic corpus. | Real or confidential documents are proposed; agree on retention, storage, and provider handling first. |
| Crawling and structured files | Continue to defer multi-page crawling and CSV/JSON. | The user explicitly changes the agreed scope. |

The existing-source security fixes and local-folder importer are approved. A cloud connector,
new format, real corpus, or non-local deployment waits for a separate decision.

## Sequential implementation plan

Each numbered task is one LLM execution batch. Finish its artifact and acceptance check before
starting the next task. Do not delegate tasks in parallel. At every checkpoint, report changed
files, commands/checks run, results, open risks, and any human decision required.

### 0. Scope, source inventory, and phase alignment — complete, read-only

The initial inventory and phase comparison are recorded in this plan. Existing file and webpage
paths use `IngestionService`, with loaders in `app/ingestion/loaders.py`; API/UI entry points and
source metadata are present. This confirms that current-source hardening is the next bounded task.

**Output:** current formats, source metadata, code-review risks, original-phase status, and
scope-decision points are recorded above. No application code changed during the inventory.

### 1. Secure the existing webpage fetch path

**Implementation:** public DNS answers are checked and the connection is pinned to a vetted IP;
redirects remain disabled; HTML responses are streamed under `MAX_WEBPAGE_BYTES`; query strings,
response bodies, and network exception messages are excluded from fetch logs. Focused IPv4/IPv6,
pinning, redirect, size, and error tests pass in the non-database suite.

Resolve F1 and F2 before broadening URL ingestion:

1. Enforce the invariant that the address checked as public is the address used for the
   connection, preserving the requested hostname for HTTP Host and TLS verification. Reject the
   request if any resolved address is non-public. Keep redirects disabled; if that changes later,
   validate every redirect target under the same invariant.
2. Stream the response and enforce a configurable maximum byte count before HTML parsing. Reject
   oversized bodies, unsupported content types, invalid URLs, and timeouts with safe client errors.
3. Avoid logging URL query strings, webpage content, or credentials. Keep enough structured
   metadata to diagnose status, duration, and byte-limit failures.

**Acceptance:** focused tests cover public and private IPv4/IPv6, mixed DNS answers, a DNS
rebinding/connection-pinning case, redirects, oversized streamed bodies, timeouts, and normal
HTML extraction. Existing no-redirect behavior remains in force.

### 2. Confirm the next source capability — complete

The original Phase 1 requires multiple document formats and a basic website page; those exist.
The user selected local-folder batch import for the existing formats. No external account, SaaS
connector, or new file format was selected.

**Output:** the source expansion is bounded to a local directory and the current extension
allowlist. Revisit only if the user requests a different source or format.

### 3. Add bounded local-folder batch import — approved

**Implementation:** `python -m app.ingestion.import_directory <folder>` prints a JSON dry-run
manifest; `--apply` indexes files sequentially using the existing service. It enforces the file
allowlist, batch and size limits, ignores hidden entries and symlinks, avoids absolute source paths,
and reports duplicates and per-file failures. The synthetic corpus dry run accepted all 15 files. A
PostgreSQL integration test passed first-run indexing, duplicate-only repeat import, query, and
re-index using isolated test schemas.

Build a local CLI/import workflow first; do not expose arbitrary server filesystem paths through a
new API route. Use an explicit root directory and an allowlist of the currently supported file
extensions. Define safe behavior for symlinks, nested directories, unreadable files, duplicates,
and partial failures. Import each document independently so one bad file does not roll back prior
successful documents. Provide a dry-run manifest and a final per-file result summary.

Preserve provenance using a stable relative path or manifest identifier, while keeping absolute
host paths out of user-facing metadata. Reuse content-hash deduplication, upload size limits,
loaders, chunking, and atomic indexing. Do not add CSV/JSON or a new embedding model in this task.

**Acceptance:** a repeat import is idempotent; unsupported, oversized, unreadable, and duplicate
files get clear outcomes; a mixed folder reports successes and failures accurately; the indexed
documents can be queried and re-indexed.

### 4. Close indexing and document-lifecycle gaps

**Implementation:** saved provenance now includes embedding model/revision, vector dimensions, and
chunk size/overlap. Queries reject known mismatches with HTTP 409; legacy rows without metadata
remain available with a warning until re-indexed. Deletion reports pending file cleanup, and startup
reconciliation removes only old UUID-named managed files after a one-hour grace period. Duplicate
status, aggregate list counts, and explicit API response models are implemented. Focused tests have
passed, including PostgreSQL indexing, retrieval, deletion, and re-index coverage.

Address the relevant source-management review findings:

- Phase 2 provenance: record embedding model identity/revision, dimensions, and the relevant
  chunking/index configuration. Detect an index/query configuration mismatch and document the
  required rebuild path. Prefer the existing metadata/configuration model; do not add migrations or
  a new metadata subsystem without first showing why it is needed.
- F3: ensure a committed document deletion cannot be reported as though nothing happened when
  upload-file cleanup fails. Log the orphan safely and provide a recoverable cleanup path.
- F7: distinguish newly indexed content from a duplicate that maps to an existing record.
- F4: fetch document summaries and chunk counts without one lazy chunk query per document.
- F8: use explicit response schemas for document and query endpoints so the API contract matches
  the actual response.

Keep synchronous operation appropriate to the 15-document local demo. Background jobs and
distributed queues remain out of scope.

**Acceptance:** duplicate, delete/cleanup failure, list, detail, and re-index outcomes are
consistent across API and UI; existing source records remain usable after failed re-indexing.

### 5. Lock down the local runtime boundary

**Implementation:** Compose publishes the database and API on loopback and overrides the API
container's database URL to use `db`. `LLM_PROVIDER` is validated at settings load; provider keys
remain environment-only. The Streamlit UI now distinguishes new and duplicate ingestion and reports
deferred cleanup. No authentication or multi-user roles were added. Compose validation passed and
PostgreSQL is healthy on host port 5433, bound to 127.0.0.1. Host-run `.env` uses the same explicit
IPv4 loopback URL; the container uses `db:5432`.

With the recommended local-only scope, bind published host ports to loopback and document that
the unauthenticated API is for the local user only. Validate `LLM_PROVIDER` against supported
providers and fail at startup on an unknown value (F5). Provide distinct host-run and Compose
database URLs so the API container connects to `db`, not its own `localhost` (F6). Keep provider
keys in environment configuration and redact them from logs and error responses.

The user confirmed that multi-user roles are out of scope. If LAN access is later requested, stop
here and agree on a single-user authentication approach, allowed browser origins, and credential
handling before implementing network exposure. Do not claim enterprise access control while the
app has no authentication or document permissions.

**Acceptance:** invalid providers fail before a user query; host and Compose startup configurations
reach the intended database; a local-only deployment is not published on all host interfaces;
secrets do not appear in logs or API errors.

### 6. Recheck RAG guardrails and operational visibility

**Implementation:** kept the existing evidence-as-untrusted system prompt and citation validation;
added a prompt-contract regression check for malicious document instructions and incomplete requested
details. This is a local prompt-contract check, not proof of model behavior; no provider call was
made. Existing citation and abstention tests pass in the focused suite.

Keep retrieved document text untrusted. Retain the existing prompt-injection benchmark and
validated-citation behavior. Add regression coverage for malicious document instructions,
unsupported questions, citation failures, and partial multi-document evidence. Log source IDs,
outcomes, durations, and safe error codes, but not document contents, full prompts, or secrets.

**Acceptance:** prompt injection cannot override system instructions; unsupported questions
abstain according to the agreed behavior; every returned citation refers to a retrieved chunk;
failures are diagnosable from redacted logs.

### 7. Human review and phase closeout

Completed `docs/reviews/source-ingestion-report-2026-12-06.md` and
`docs/reviews/data-security-implementation-2026-12-06.md`, mapping accepted review findings to
changes and evidence. The original folder-import integration run took 21 minutes. A focused runtime
check on 2026-12-15 passed in 4.13 seconds via `127.0.0.1` (0.20 seconds in the test body); the same
test passed via `localhost` with a 5-second connection timeout in 5.47 seconds (0.12 seconds in the
test body, 5.19 seconds in fixture setup). The large delay was not reproduced, but the setup timing
points to the connection path. The integration fixture now applies a 5-second connection timeout
when none is supplied, and local runs should use the explicit IPv4 Compose address. Keep watching
runtime if a full suite is run again. Stop for human review before adding a real connector,
confidential documents, authentication, or network access.

The paused 60-case evaluation may be resumed later as a separate workstream. Once complete, review
the full results and flagged/sample answers before setting its answer-quality gate.

## Explicitly deferred initial-roadmap work

- Phase 8 user accounts, roles, and document-level permission enforcement: deferred because the
  approved product scope is one local user. Revisit before any multi-user or network-accessible
  deployment.
- Phase 9 production images, database migrations, backup/recovery, production monitoring, and
  deployment runbooks: deferred; local Docker Compose is not a production deployment.
- Phase 6/7 answer-quality completion and gate: paused at 21/60 by request. Resume from the saved
  checkpoint when evaluation work restarts; do not infer a gate from partial metrics.

## Agent execution protocol

For each task, the LLM should:

1. Read `AGENTS.md`, the relevant ADRs, and the target code before editing.
2. State the narrow task and acceptance conditions in the progress log.
3. Implement only that task; avoid unrelated refactors and new dependencies unless the task
   demonstrates they are necessary.
4. Run the task's targeted checks when authorized, inspect the resulting diff, and record exact
   output and limitations.
5. Stop at the human checkpoint instead of silently changing the scope.

No provider calls are needed for the source-ingestion and local security work. Preserve the free
model quota for the paused evaluation unless a later task explicitly requires it.
