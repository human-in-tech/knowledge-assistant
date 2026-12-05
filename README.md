# Enterprise GenAI Knowledge Assistant

A local, modular RAG prototype for ingesting documents and answering questions with source citations. The implementation follows the project foundation in `project specification.md.txt` and keeps ingestion, retrieval, and model providers behind separate interfaces.

## Requirements

- Python 3.11 or newer (the container image uses Python 3.12).
- Docker Desktop with Docker Compose for PostgreSQL + pgvector.
- An OpenRouter API key for answer generation. Embeddings use a local Sentence Transformers model and download model weights on first use.

## Quick start

In Windows PowerShell:

```powershell
Copy-Item .env.example .env
#This is only to be copied when you're running it for the first time btw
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

## Supported ingestion

PDF, DOCX, TXT, Markdown, and a single webpage URL. CSV/JSON, multi-page crawling, authentication, and document-level permissions are outside this initial MVP. File and URL ingestion is synchronous and intended for local-scale experiments.

## API

- `GET /health`
- `POST /documents/upload` (`multipart/form-data`, field `file`)
- `POST /documents/ingest` (`{"url": "https://..."}`)
- `GET /documents` and `GET /documents/{id}`
- `DELETE /documents/{id}`
- `POST /documents/{id}/reindex`
- `POST /query` (`{"query": "...", "top_k": 5}`)

Query requests may include `document_ids` to restrict retrieval to selected documents; omitting it preserves the all-document behavior. Query responses include `answer`, citations, retrieved passages, model/usage metadata, abstention status, and latency. Citations are accepted only when they identify retrieved chunks; a response without a valid citation is treated as an abstention. Web ingestion checks that hostnames resolve to public addresses and does not follow redirects.

Re-indexing uses the stored uploaded file or fetches the stored webpage URL again. It preserves the document ID and replaces the existing chunks only after extraction and embedding succeed. If the source is unavailable, the content conflicts with another indexed document, or indexing fails, the previous index is retained. Re-indexing uses the currently configured embedding model and dimensions; changing that model requires a planned full-corpus rebuild.

## Configuration

Copy `.env.example` and adjust database, embedding, retrieval, provider, and generation settings. Retrieval embeds the full query and useful clauses, merges their results with reciprocal-rank fusion, then filters candidates by cosine similarity and meaningful query-term coverage. The configured coverage floor applies to the full query; clause results use a 0.3 floor so each fact in a multi-part question can retrieve its own evidence. Tune these values against representative labeled data. `OPENROUTER_REASONING_ENABLED=false` is the default because this RAG flow needs a concise cited answer, and reasoning-first models can otherwise exhaust the output budget before returning one. The same embedding model and dimensions must be used for both indexing and query embeddings. Changing the embedding model requires re-indexing the corpus. Never commit `.env` or provider credentials.

## Development

Run unit tests with `pytest`. PostgreSQL integration tests use `TEST_DATABASE_URL` and create/drop a uniquely named test schema inside that database; use a disposable local test database, never production. Without `TEST_DATABASE_URL`, those tests are reported as skipped. Technical decisions are recorded in `docs/decisions/`, and dated progress and rationale are recorded in `Thought Process.md`.

The evaluation corpus in `evaluation/fixtures/` is synthetic. With PostgreSQL running, index it once with `python -m evaluation.seed_synthetic`. Run retrieval evaluation independently of answer generation with `python -m evaluation.run_retrieval evaluation/dataset.example.jsonl --k 5`. For live end-to-end evaluation, start the API with an OpenRouter key configured locally, then run `python -m evaluation.run_end_to_end evaluation/dataset.example.jsonl --k 5`. Both runners can write a JSON report with `--report PATH` and include an acceptance result. The current gates are Recall@5 at least 90%, MRR at least 1.0, and unsupported retrieval no more than 10%; configure them with the `EVALUATION_*` variables in `.env`. The evaluator checks expected evidence, abstention, citation references, latency, and token use when reported; answer correctness and semantic support still require human review.
