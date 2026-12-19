# Local Workspace and Public Demo

**Status:** Application changes and local corpus seeding complete; public hosting is not provisioned.
**Updated:** 2026-12-19

## Modes

| Mode | Corpus and interface | Allowed actions |
|---|---|---|
| `local` | Editable workspace using a local database and upload directory | Query, browse documents, upload files, ingest one webpage, re-index, delete, and use the folder-import CLI |
| `demo` | Guided read-only interface using a separate database seeded with synthetic documents | Query, browse the document list, inspect excerpts and citations |

The API reports the active profile at `GET /capabilities`. The UI uses that response to render the appropriate experience. The API independently rejects corpus mutations in demo mode with HTTP 403. Missing `APP_MODE` defaults to `demo`; local development must set `APP_MODE=local` explicitly.

Demo queries use a persistent, database-backed global cap of 40 attempts per UTC day by default. Attempts are reserved before generation, so failures count and process restarts do not reset the limit. Quota-store failures stop the request with HTTP 503; an exhausted cap returns HTTP 429. Tune the cap below the selected provider's current free allowance before public launch.

## Synthetic Corpus

The corpus source is `evaluation/fixtures/fablepoint_comics_demo/documents/`: 12 synthetic PDF, DOCX, Markdown, and text files. The adjacent `demo_questions.md` contains 20 suggested questions, expected answers, and evidence notes. The guided overview and four visible starter questions are based on this corpus. No real company or personal documents are included.

Each mode uses its own database and upload directory. The local and staging demo databases currently each contain 12 indexed documents. Seeding uses the folder importer after reviewing its dry-run manifest; it does not call the answer-generation provider.

## Preserved Local Data

Before switching the local app, the previous `knowledge` database was saved to the ignored `data/backups/local-pre-fablepoint-20261219.dump`, and the previous managed upload files were copied under `data/backups/uploads/`. The archive listing was validated. The old database remains intact; the active local `.env` and Compose API now point to the new `knowledge_local` database and `data/uploads/fablepoint-local/`. The staging demo copy uses `knowledge_demo` and `data/uploads/fablepoint-demo/`.

## Launch Boundary

This work prepares the application for separate local and hosted configurations; it does not publish a service. A public deployment must set `APP_MODE=demo` on the API and Streamlit services, use a dedicated database containing only this synthetic corpus, configure `API_URL`, and keep provider secrets in the hosting secret store. The public service has no authentication, so do not point it at local or confidential data.
