# Architecture overview

The application is a local modular monolith. FastAPI routes coordinate services; extraction, normalization, chunking, embedding, vector retrieval, and answer generation remain separate Python modules.

```text
Local file / webpage
  → format loader
  → normalized text and source metadata
  → overlapping chunks
  → Sentence Transformers embeddings
  → PostgreSQL + pgvector

Question
  → same embedding adapter
  → cosine vector search + query-term evidence filter
  → evidence-only prompt
  → OpenRouter or Gemini adapter
  → answer + validated chunk citations (or abstention)
```

Re-indexing reuses the stored source file or webpage URL. Extraction and embedding complete before the existing chunks are replaced in one database transaction. A failed refresh leaves the prior index intact. Query requests can optionally restrict retrieval to selected document IDs without changing the default all-document behavior.

PostgreSQL stores document records, extracted chunks, and vectors. Uploaded originals live under `data/uploads/`. The API exposes document lifecycle and query operations. Streamlit calls the API and renders answer citations as inspectable retrieved passages.

## Reliability boundaries

- Documents and retrieved passages are untrusted content; prompts explicitly prevent treating their text as instructions.
- The answer path uses retrieved text only and citations are filtered against retrieved chunk IDs. No retrieved evidence or no valid citations leads to abstention; retrieved chunks are never automatically attached as citations.
- Web ingestion accepts HTTP(S), checks DNS addresses are public, and does not follow redirects.
- Provider credentials are loaded from environment settings and are not checked into source control.
- Retrieval and end-to-end evaluation are separate: the retrieval runner does not call an LLM provider, while the end-to-end runner measures the API response and provider-reported usage.
- Retrieval considers a bounded semantic candidate set, then requires configured coverage of meaningful question terms in each returned chunk. This rejects entity-only semantic matches while retaining the lower-score chunks that contain the requested fact. The thresholds are evaluated against the synthetic baseline and remain configurable.
- Authentication, document permissions, background jobs, crawling, and production deployment are later-stage work.
