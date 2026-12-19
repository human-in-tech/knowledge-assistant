# Local Workspace and Public Demo

**Status:** Public read-only demo deployed.
**Updated:** 2026-12-20

**Live app:** [https://web-production-766a8449.up.railway.app/](https://web-production-766a8449.up.railway.app/)
**Walkthrough:** [Watch the demo video](https://drive.google.com/file/d/1xCKHl9BmSCCgAWCRvgziiod3cbDeB9_X/view?usp=drive_link)
**Project files:** [Google Drive folder](https://drive.google.com/drive/folders/1SZ2dMaRzId7rQMkgNHPTRlm3uIMz2C_y)
**Source repository:** [https://github.com/human-in-tech/knowledge-assistant](https://github.com/human-in-tech/knowledge-assistant)

**Hosting:** Railway Free plan. Services may sleep when idle and stop when the monthly usage allowance is exhausted; see [Railway's Free plan](https://docs.railway.com/pricing/free-plan).

## Modes

| Mode | Corpus and interface | Allowed actions |
|---|---|---|
| `local` | Editable workspace using a local database and upload directory | Query, browse documents, upload files, ingest one webpage, re-index, delete, and use the folder-import CLI |
| `demo` | Guided read-only interface using a separate database seeded with synthetic documents | Query, browse the document list, inspect excerpts and citations |

The API reports the active profile at `GET /capabilities`. The UI uses that response to render the appropriate experience. The API independently rejects corpus mutations in demo mode with HTTP 403. Missing `APP_MODE` defaults to `demo`; local development must set `APP_MODE=local` explicitly.

Demo queries use a persistent, database-backed global cap of 40 attempts per UTC day by default. Attempts are reserved before generation, so failures count and process restarts do not reset the limit. Quota-store failures stop the request with HTTP 503; an exhausted cap returns HTTP 429. Keep the configured cap within the selected provider's current allowance and check the host/provider dashboards when changing the limit.

## Synthetic Corpus

The corpus source is `evaluation/fixtures/fablepoint_comics_demo/documents/`: 12 synthetic PDF, DOCX, Markdown, and text files. The adjacent `demo_questions.md` contains 20 suggested questions, expected answers, and evidence notes. The guided overview and four visible starter questions are based on this corpus. No real company or personal documents are included.

Each mode uses its own database and upload directory. The local and hosted demo databases are kept separate; the current synthetic corpus contains 12 indexed documents. Seeding uses the folder importer after reviewing its dry-run manifest; it does not call the answer-generation provider.

## Preserved Local Data

Before switching the local app, the previous `knowledge` database was saved to the ignored `data/backups/local-pre-fablepoint-20261219.dump`, and the previous managed upload files were copied under `data/backups/uploads/`. The archive listing was validated. The old database remains intact; the active local `.env` and Compose API now point to the new `knowledge_local` database and `data/uploads/fablepoint-local/`. The hosted demo uses `knowledge_demo` and `data/uploads/fablepoint-demo/`.

## Public Deployment and Access Boundary

The public read-only demo is available at the live app link above. The hosted profile is intended to use a separate database seeded only with the synthetic corpus; local workspace data stays separate. The API enforces the demo profile and rejects corpus mutations.

The public service has no authentication, multi-user access control, or document-level permissions. It is for evaluation with synthetic documents only; do not connect it to local or confidential data. See [`railway-deployment.md`](railway-deployment.md) for deployment topology and operational checks.
