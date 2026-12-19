# Enterprise GenAI Knowledge Assistant

A citation-grounded knowledge assistant with two configured profiles: a full-featured local workspace and a read-only public demo. Both use the same application code; the demo runs against its own database seeded with synthetic documents.

## Project evaluation

- **Live demo:** [Open the deployed app](https://web-production-766a8449.up.railway.app/)
- **Walkthrough video:** [Watch the demo walkthrough](https://drive.google.com/file/d/1xCKHl9BmSCCgAWCRvgziiod3cbDeB9_X/view?usp=drive_link)
- **Project files:** [Google Drive folder](https://drive.google.com/drive/folders/1SZ2dMaRzId7rQMkgNHPTRlm3uIMz2C_y)
- **Navigation guides:** [PDF](docs/project-evaluation-guide.pdf) | [Markdown](docs/project-evaluation-guide.md)

The public app is a read-only demo using the fictional Fablepoint corpus and runs on Railway Free. The service may sleep when idle; the walkthrough is the quickest way to see the intended user flow.

## Requirements

- Python 3.11 or newer (the container image uses Python 3.12).
- Docker Desktop with Docker Compose for PostgreSQL + pgvector.
- An OpenRouter API key for answer generation. Embeddings use a local Sentence Transformers model and download model weights on first use.

## Quick start

In Windows PowerShell:

```powershell
Copy-Item .env.example .env
# Copy this file once when creating the local environment.
# Keep APP_MODE=local for the editable local workspace.
# Set OPENROUTER_API_KEY in .env (or configure Gemini and LLM_PROVIDER=gemini)
docker compose up -d db
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev,ui]"
python -m uvicorn app.main:app --reload
```

In a second terminal, activate the same `.venv` and run `python -m streamlit run frontend/app.py`. Using `python -m` works whether Streamlit's launcher script is installed inside the virtual environment or inherited from Anaconda. Open the Streamlit address shown in the terminal. API docs are at `http://localhost:8000/docs`.

Python 3.11 also works for local development. If PowerShell blocks venv activation, run the venv executables directly, for example `\.venv\Scripts\python.exe -m uvicorn app.main:app --reload`.

Database tables and the pgvector extension are initialized when the API starts. Original uploaded files are stored under `data/uploads/`.

For a fully containerized local run, create `.env`, keep `APP_MODE=local`, set the provider key, then run `docker compose up -d --build`. Compose overrides `DATABASE_URL` inside the API container to use the `db` service; the `.env.example` 127.0.0.1 address on port 5433 is for running the API directly on the host. Local database and API ports are published on loopback only.

Port 5433 speaks PostgreSQL's database protocol, not HTTP, so opening it in a browser will not show a page. The API and its docs are at `http://127.0.0.1:8000` and `http://127.0.0.1:8000/docs`.

`APP_MODE` accepts `local` or `demo`. If it is missing, the API starts in the read-only `demo` profile. Local developers should explicitly set `APP_MODE=local`. A public demo must use `APP_MODE=demo`, a distinct `DATABASE_URL`, and only the synthetic corpus. The API rejects upload, URL-ingest, re-index, and delete requests in demo mode; hiding those controls in Streamlit is only a usability layer. There is no authentication or multi-user access control.

The deployed demo is available at [the live app](https://web-production-766a8449.up.railway.app/). Its shared daily query cap defaults to `DEMO_DAILY_QUERY_LIMIT=40`; the active value is configured in Railway, and failed generation attempts count toward the cap. Keep the demo database separate from local data and provider credentials in the host's secret store. The public demo has no authentication or multi-user access control.

For a separate deployment, configure `API_URL` in the Streamlit service, set `APP_MODE=demo` in both services, and seed a dedicated synthetic-only database. Repository settings describe how to run the service; they do not deploy or expose it by themselves.

See [`docs/public-demo-mode.md`](docs/public-demo-mode.md) for the current profile split, demo corpus, and access boundaries.

See [`docs/railway-deployment.md`](docs/railway-deployment.md) for the Railway service topology, environment variables, private-network setup, corpus seed procedure, and health checks.

## Supported ingestion

PDF, DOCX, TXT, Markdown, a single webpage URL, and a local folder import for those same file types. CSV/JSON, multi-page crawling, authentication, multi-user roles, and document-level permissions are outside this local MVP. File, folder, and URL ingestion is synchronous and intended for local-scale experiments.

Preview a local folder import first; this prints a JSON manifest without changing the index:

```powershell
python -m app.ingestion.import_directory "C:\path\to\documents"
```

Index the supported files after reviewing the manifest:

```powershell
python -m app.ingestion.import_directory "C:\path\to\documents" --apply
```

The importer walks nested directories, ignores hidden entries and symbolic links, skips unsupported and oversized files, and reports duplicates or per-file failures without rolling back successful documents. `MAX_BATCH_IMPORT_FILES` bounds the number of supported files considered in one batch. The manifest uses relative paths and does not include the machine's absolute folder path.

The current synthetic walkthrough corpus is in `evaluation/fixtures/fablepoint_comics_demo/documents/` (12 files: PDF, DOCX, Markdown, and plain text). Its `demo_questions.md` contains 20 suggested questions with expected answers and evidence notes. For a fresh, dedicated local or demo database, review the dry-run manifest and then import the corpus with `--apply`. The importer adds or recognizes documents by content hash; it does not erase existing documents. Back up existing local data before replacing it.

## API

- `GET /health`
- `GET /capabilities` (reports the effective app mode and enabled corpus actions)
- `POST /documents/upload` (`multipart/form-data`, field `file`)
- `POST /documents/ingest` (`{"url": "https://..."}`)
- `GET /documents` and `GET /documents/{id}`
- `DELETE /documents/{id}`
- `POST /documents/{id}/reindex`
- `POST /query` (`{"query": "...", "top_k": 5}`)

Query requests may include `document_ids` to restrict retrieval to selected documents; omitting it preserves the all-document behavior. Query responses include `answer`, citations, retrieved passages, model/usage metadata, abstention status, and latency. Citations are accepted only when they identify retrieved chunks; a response without a valid citation is treated as an abstention. Web ingestion pins the connection to a checked public IP, does not follow redirects, and enforces `MAX_WEBPAGE_BYTES` before parsing.

In demo mode, `POST /query` is subject to a database-backed global UTC daily cap. The count is reserved before model generation, including attempts that later fail, so process restarts do not reset the budget. A reached cap returns HTTP 429; if quota accounting is unavailable, the API fails closed with HTTP 503.

Re-indexing uses the stored uploaded file or fetches the stored webpage URL again. It preserves the document ID and replaces the existing chunks only after extraction and embedding succeed. If the source is unavailable, the content conflicts with another indexed document, or indexing fails, the previous index is retained. New and re-indexed documents record the embedding model/revision, dimensions, and chunk settings. Queries stop with a conflict if records with saved provenance do not match the active index settings; re-index the full corpus to change the model, revision, or chunk settings. Changing embedding dimensions needs a compatible pgvector schema rebuild and re-ingestion of the original source files; automatic migrations are outside this local MVP. Older records without provenance remain usable with a warning until re-indexed, because their original settings cannot be verified. If `EMBEDDING_MODEL_REVISION` is unset, the resolved model revision is recorded when available.

Deleting a document commits the database deletion first and reports whether removing its uploaded source is still pending. Startup cleanup only removes old, app-managed UUID-named files after a one-hour grace period, leaving unrelated files in the upload directory untouched.

## Configuration

Copy `.env.example` and adjust app mode, database, embedding, retrieval, provider, and generation settings. Retrieval embeds the full query and useful clauses, merges their results with reciprocal-rank fusion, then filters candidates by cosine similarity and meaningful query-term coverage. The configured coverage floor applies to the full query; clause results use a 0.3 floor so each fact in a multi-part question can retrieve its own evidence. Tune these values against representative labeled data. `OPENROUTER_REASONING_ENABLED=false` is the default because this RAG flow needs a concise cited answer, and reasoning-first models can otherwise exhaust the output budget before returning one. The same embedding model and dimensions must be used for both indexing and query embeddings. Changing the embedding model requires re-indexing the corpus. Never commit `.env` or provider credentials.

## Development

Run unit tests with `pytest`. PostgreSQL integration tests use `TEST_DATABASE_URL` and create/drop a uniquely named test schema inside that database; use a disposable local test database, never production. For the local Compose database, use `postgresql+psycopg://assistant:assistant@127.0.0.1:5433/knowledge_local`; the fixture adds a 5-second connection timeout unless the URL already sets one. Prefer the explicit IPv4 address over `localhost` on Docker Desktop. Without `TEST_DATABASE_URL`, integration tests are reported as skipped. Technical decisions are recorded in `docs/decisions/`, and dated progress and rationale are recorded in `Thought Process.md`.

The evaluation corpus in `evaluation/fixtures/` is synthetic. With PostgreSQL running, index it once with `python -m evaluation.seed_synthetic`. Run retrieval evaluation independently of answer generation with `python -m evaluation.run_retrieval evaluation/dataset.example.jsonl --k 5`. For live end-to-end evaluation, start the API with an OpenRouter key configured locally, then run `python -m evaluation.run_end_to_end evaluation/dataset.example.jsonl --k 5`. Both runners can write a JSON report with `--report PATH` and include an acceptance result. The current gates are Recall@5 at least 90%, MRR at least 1.0, and unsupported retrieval no more than 10%; configure them with the `EVALUATION_*` variables in `.env`. The evaluator checks expected evidence, abstention, citation references, latency, and token use when reported; answer correctness and semantic support still require human review.
