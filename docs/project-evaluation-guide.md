# Enterprise GenAI Knowledge Assistant

**Project evaluation guide · Updated 2026-12-20**

## Start here

- **Live app:** [Open the deployed read-only demo](https://web-production-766a8449.up.railway.app/)
- **Walkthrough:** [Watch the demo video](https://drive.google.com/file/d/1xCKHl9BmSCCgAWCRvgziiod3cbDeB9_X/view?usp=drive_link)
- **Project files:** [Google Drive folder](https://drive.google.com/drive/folders/1SZ2dMaRzId7rQMkgNHPTRlm3uIMz2C_y)
- **Source repository:** [GitHub](https://github.com/human-in-tech/knowledge-assistant)

The app runs on Railway Free and may sleep while idle; allow time for it to wake, or watch the walkthrough first.

## What to evaluate

This prototype answers questions over a small document collection and lets the user inspect the source passages behind each answer. The public demo uses 12 synthetic documents about a fictional comic publisher. It supports PDF, DOCX, Markdown, and plain-text sources; the hosted demo is read-only.

Suggested path:

1. Open the live app and review the synthetic document list.
2. Ask one of the suggested questions or select a document and ask your own.
3. Expand a citation and compare the cited passage with the answer. The system is designed to abstain when it cannot produce an answer with a valid evidence reference.

## How a query is answered

The Streamlit interface sends the question to a FastAPI service. The retrieval layer creates query variants, searches embeddings stored in PostgreSQL with pgvector, and filters candidates for meaningful query-term coverage. The answer layer receives retrieved evidence, validates citations against retrieved chunk IDs, and returns a cited answer or an abstention.

## Code map

| Entry point | What to inspect |
|---|---|
| [frontend/app.py](../frontend/app.py) | Streamlit demo flow, suggested questions, document selection, citation expanders |
| [app/api/routes.py](../app/api/routes.py) | API operations and server-side read-only demo guard |
| [app/retrieval/service.py](../app/retrieval/service.py) | Query variants, vector search, reciprocal-rank fusion, evidence-term filtering |
| [app/rag/pipeline.py](../app/rag/pipeline.py) | Retrieval-to-answer orchestration and citation/abstention handling |
| [app/generation/service.py](../app/generation/service.py) | Evidence-only prompt and citation-reference validation |
| [Architecture overview](architecture.md) | System components and reliability boundaries |

## Validation and limits

The project log records checks from 2026-12-19: 84 unit tests, 4 PostgreSQL integration tests, 3 Streamlit UI tests, and demo API smoke checks that observed demo mode, 12 readable documents, and HTTP 403 responses for corpus mutations. These are dated project records; they were not rerun for this guide.

**Evaluation context:** The partial 21/60 checkpoint and saved consultancy metrics refer to the previous 15-document synthetic consultancy corpus. They are retained for history and do not measure the current Fablepoint demo. No scored end-to-end answer-quality benchmark is recorded for the current 12-document corpus.

**Boundaries:** The public demo uses synthetic data and has no authentication, multi-user access control, or document-level permissions. Its shared daily query cap is a usage safeguard, not an identity or access-control system.

For the local setup and full API reference, see the [README](../README.md). For technical decisions and the dated evaluation history, use the linked source files above and the [working notes](../Thought%20Process.md).
