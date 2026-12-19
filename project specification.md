# Enterprise GenAI Knowledge Assistant
## Project Foundation, Architecture & Development Roadmap

**Project type:** Software Engineering / Applied GenAI  
**Development approach:** Incremental, modular implementation  
**Initial deployment target:** Local development environment  
**LLM integration:** API-based, initially through OpenRouter
**Primary language:** Python

---

# 1. Project Overview

## 1.1 Objective

Build an enterprise-oriented GenAI Knowledge Assistant that enables users to query information across an organisation's technical and business documentation through a natural-language interface.

The system will ingest documents from different sources, process and index their contents, retrieve relevant information in response to user queries, and generate answers grounded in the retrieved evidence.

The system should provide:

- Document ingestion from multiple formats and sources.
- Text extraction, preprocessing, chunking, and metadata preservation.
- An embedding-based knowledge repository.
- Semantic and eventually hybrid information retrieval.
- Retrieval-Augmented Generation (RAG).
- Source attribution and citation-grounded responses.
- API access to the knowledge assistant.
- A lightweight user interface.
- Configurable prompts and model settings.
- Automated evaluation of retrieval and answer quality.
- Guardrails for unsupported answers and malicious inputs.
- Logging, observability, and performance monitoring.

## 1.2 Intended use case

The initial application will operate over publicly accessible company documentation.

Potential document sources include:

- Company websites and technical documentation.
- PDF documents, reports, and manuals.
- Microsoft Word documents.
- Plain-text and Markdown documents.
- HTML pages and scraped website content.
- Structured files such as CSV and JSON (introduced in a later phase).

Example use case:

A user uploads or indexes a company's technical documentation and asks:

> What services does this company provide, and what are the technical requirements for integrating with its platform?

The system should:
1. Understand the user's query.
2. Retrieve relevant information from the indexed knowledge repository.
3. Generate an answer using the retrieved information.
4. Attach references to the supporting documents and passages.
5. Indicate when sufficient supporting information cannot be found.

## 1.3 Engineering principles

The following principles should guide development.

**1. Modular architecture**

Each major responsibility should be implemented as an independently understandable module with clearly defined interfaces.

**2. Incremental development**

Build a working baseline first. Introduce advanced functionality only when the existing implementation provides a stable foundation.

**3. Separation of concerns**

Document ingestion, processing, indexing, retrieval, generation, evaluation, and API delivery should not be tightly coupled.

**4. Configurable integrations**

LLM providers, embedding models, retrieval parameters, and prompts should be configurable rather than hardcoded throughout the application.

**5. Reliability over feature count**

A smaller system that consistently produces traceable answers is preferable to a large system with unreliable behaviour.

**6. Observability from the beginning**

Record meaningful operational events, errors, execution times, and relevant pipeline metadata.

**7. Maintainability**

Use type hints, structured logging, tests, clear documentation, and consistent naming conventions.

---

# 2. Scope and Development Boundaries

The project will be developed in stages.


| Capability | Initial MVP |
|---|---|---|
| PDF ingestion | Yes | 
| Word ingestion | Yes | 
| Website ingestion | Basic | 
| Text/Markdown ingestion | Yes | 
| CSV/JSON ingestion | No | 
| Text chunking | Basic | 
| Embeddings | Yes | 
| Vector database | Yes | 
| Semantic retrieval | Yes | 
| Hybrid retrieval | No | 
| Reranking | No | 
| RAG generation | Yes | 
| Source citations | Yes | 
| Basic API | Yes | 
| Lightweight UI | Yes | 
| Automated evaluation | Basic | 
| Prompt management | Basic | 
| Guardrails | Basic | 
| Observability | Basic | 
| Authentication | No | 
| Document-level permissions | No 
| Production deployment | No 

The initial MVP is not to be represented as a production-secure enterprise solution.

---

# 3. High-Level System Architecture

The system should follow a modular, layered architecture.

## 3.1 Main components

### A. Document ingestion layer

Responsible for acquiring documents from supported sources.

Initial sources:
- Local file uploads.
- PDF files.
- DOCX files.
- TXT files.
- Markdown files.
- Individual website pages.

Responsibilities:
- Validate file types.
- Validate file sizes.
- Extract content.
- Record source information.
- Assign document identifiers.
- Detect duplicate documents.
- Handle extraction failures.

Future responsibilities:
- Incremental document updates.
- Additional document connectors.

### B. Document processing layer

Responsible for converting extracted content into a consistent representation suitable for indexing.

Responsibilities:
- Text normalisation.
- Removal of irrelevant formatting and boilerplate.
- Preservation of document structure where possible.
- Chunk generation.
- Metadata association.
- Chunk identifier generation.

Each chunk should retain information about its origin.

Example metadata:

```json
{
  "document_id": "doc_001",
  "document_name": "technical_manual.pdf",
  "source_type": "pdf",
  "source_uri": "uploads/technical_manual.pdf",
  "page_number": 12,
  "chunk_index": 4,
  "section": "API Authentication",
  "content": "..."
}
```

Metadata will evolve depending on the source format.

### C. Embedding and indexing layer

Responsible for transforming document chunks into vector representations and storing them.

Responsibilities:
- Generate embeddings.
- Maintain embedding model information.
- Store vectors.
- Store associated chunk metadata.
- Support similarity search.
- Support document-level indexing and deletion.
- Prevent accidental duplicate indexing.

The embedding model should be independent of the LLM used for answer generation.

### D. Retrieval layer

Responsible for finding the most relevant information for a user's query.

Initial functionality:
- Accept a natural-language query.
- Generate its embedding.
- Search the vector repository.
- Return the top-k relevant chunks.
- Include similarity or distance information.
- Preserve source metadata.

Future functionality:
- Keyword retrieval.
- Hybrid search.
- Metadata filtering.
- Reranking.
- Query transformation.
- Context compression.

### E. RAG generation layer

Responsible for constructing the context and generating grounded responses.

Responsibilities:
- Construct prompts.
- Pass retrieved chunks as context.
- Instruct the LLM to answer using supplied evidence.
- Generate structured responses.
- Associate citations with retrieved sources.
- Handle insufficient evidence.
- Handle provider errors and malformed responses.

The model must not be treated as the source of truth. Retrieved documentation is the source of truth.

### F. API layer

Expose application functionality through a REST API.

Initial endpoints:

| Endpoint | Responsibility |
|---|---|
| `POST /documents/upload` | Upload a supported document |
| `POST /documents/ingest` | Trigger document processing |
| `GET /documents` | List indexed documents |
| `GET /documents/{id}` | Retrieve document metadata |
| `DELETE /documents/{id}` | Delete a document and its indexed chunks |
| `POST /query` | Submit a question and receive an answer |
| `GET /health` | Application health check |

Endpoint details and request/response schemas should be documented during implementation.

### G. Application interface

A lightweight UI will allow users to:

- Upload documents.
- View indexed documents.
- Submit questions.
- Read generated responses.
- Inspect citations and source passages.
- View basic document and system status.

The interface should remain simple. Backend correctness takes priority over frontend polish.

### H. Evaluation and observability layer

Responsible for monitoring application quality and operational behaviour.

Initial functionality:
- Structured application logs.
- Retrieval latency.
- LLM response latency.
- Token usage where available.
- Provider errors.
- Retrieved chunk information.
- Basic evaluation reports.

Future functionality:
- Retrieval evaluation.
- Answer correctness evaluation.
- Citation faithfulness evaluation.
- Hallucination and abstention evaluation.
- Request tracing.
- Monitoring dashboards.
- Cost tracking.

---

# 4. Proposed Technology Stack

The following is the initial recommended stack. Individual choices can be revised through documented architectural decisions.

| Layer | Proposed technology |
|---|---|
| Programming language | Python 3.12+ |
| Backend framework | FastAPI |
| API validation | Pydantic |
| Document parsing – PDF | PyMuPDF |
| Document parsing – Word | python-docx |
| HTML extraction | BeautifulSoup4 / Trafilatura |
| Text processing | Python standard libraries initially |
| Embedding models | Sentence Transformers or API-based embeddings |
| Vector storage | PostgreSQL + pgvector |
| Metadata storage | PostgreSQL |
| LLM integration | OpenRouter initially, with Gemini provider support |
| HTTP client | httpx |
| Frontend | Streamlit initially |
| Testing | pytest |
| Configuration | Environment variables + Pydantic Settings |
| Logging | Python logging with structured output |
| Containerisation | Docker and Docker Compose |
| Version control | Git |

## 4.1 LLM integration

The system should have an abstraction around LLM providers.

Initial providers:
- OpenRouter

The application should not depend directly on provider-specific response formats throughout the codebase.

Define a common interface for:
- Sending generation requests.
- Receiving model responses.
- Configuring temperature and token limits.
- Handling timeouts and errors.
- Tracking usage information when available.

Provider-specific implementations should be isolated.

## 4.2 Embedding integration

Embedding generation should also have a clearly defined interface.

Initially, use one embedding model consistently for the document corpus and query embeddings.

Important considerations:
- The query and document embedding models must be compatible.
- Embedding dimensions must be consistent with the database schema.
- Changing embedding models requires re-embedding existing chunks.
- Record the model name and version used to generate embeddings.

Do not introduce multiple embedding models during the initial MVP.

## 4.3 Database strategy

Use PostgreSQL with pgvector from the beginning.

This provides:
- Persistent document metadata.
- Persistent chunk storage.
- Vector similarity search.
- Relational associations between documents and chunks.
- A reasonable foundation for future filtering and access control.

Avoid maintaining separate, independently managed metadata and vector databases in the initial implementation.

Store original files in local storage during development, with a clear abstraction that allows migration to object storage later.

---

# 5. Development Phases

Development should proceed through the following phases.

Each phase must produce a working deliverable before the next major phase begins.

## Phase 0 — Project setup and architecture

**Objective:** Establish the development environment and project foundation.

Tasks:

1. Initialise the Git repository.
2. Establish the Python project structure.
3. Configure dependency management.
4. Set up environment configuration.
5. Configure Docker Compose.
6. Set up PostgreSQL with pgvector.
7. Configure FastAPI.
8. Establish logging conventions.
9. Configure pytest.
10. Write the initial README and architecture documentation.

Deliverables:
- Runnable application skeleton.
- Database connection.
- Health endpoint.
- Working development environment.
- Documented setup instructions.

Acceptance criteria:
- Application starts successfully.
- Database connection works.
- Health endpoint returns a valid response.
- Environment-specific secrets are not committed.
- Basic tests pass.

## Phase 1 — Document ingestion

**Objective:** Ingest documents and extract their contents reliably.

Tasks:

1. Define the document data model.
2. Implement file validation.
3. Implement PDF extraction.
4. Implement DOCX extraction.
5. Implement TXT and Markdown extraction.
6. Implement basic website-page extraction.
7. Standardise extracted content.
8. Generate document identifiers.
9. Store document metadata.
10. Handle invalid and unsupported documents.

Deliverables:
- Document ingestion module.
- Supported document parsers.
- Document metadata persistence.
- Extraction error handling.

Acceptance criteria:
- Supported documents can be ingested.
- Extracted content can be inspected.
- Source metadata is preserved.
- Failed extraction does not corrupt existing records.
- Duplicate ingestion is handled predictably.

## Phase 2 — Chunking and knowledge indexing

**Objective:** Convert documents into searchable chunks and build the embedding repository.

Tasks:

1. Define the chunk data model.
2. Implement a basic chunking strategy.
3. Support configurable chunk size and overlap.
4. Preserve document and section metadata.
5. Implement embedding generation.
6. Integrate PostgreSQL and pgvector.
7. Persist chunk contents and embeddings.
8. Implement indexing status tracking.
9. Implement document deletion and re-indexing.
10. Add tests for chunk generation and indexing.

Deliverables:
- Chunking module.
- Embedding module.
- Persistent vector repository.
- Document-to-chunk relationships.

Acceptance criteria:
- Documents can be chunked deterministically.
- Every chunk retains its source information.
- Embeddings are stored successfully.
- Similarity search can be performed against stored vectors.
- Deleting a document removes its associated indexed content.

## Phase 3 — Retrieval pipeline

**Objective:** Retrieve relevant document chunks in response to user queries.

Tasks:

1. Implement query embedding generation.
2. Implement vector similarity search.
3. Add configurable top-k retrieval.
4. Return similarity scores.
5. Return source metadata.
6. Add basic metadata filtering.
7. Implement retrieval error handling.
8. Create test queries against the indexed corpus.

Deliverables:
- Standalone retrieval service.
- Search interface.
- Retrieval test suite.

Acceptance criteria:
- Queries return relevant chunks.
- Results include document references and metadata.
- Retrieval works independently of LLM generation.
- Empty and irrelevant queries are handled appropriately.

## Phase 4 — RAG generation

**Objective:** Generate answers using retrieved evidence.

Tasks:

1. Define the LLM provider interface.
2. Implement the initial OpenRouter integration.
3. Add Gemini support through a separate provider adapter if required.
4. Implement prompt construction.
5. Pass retrieved context to the model.
6. Define a structured answer schema.
7. Implement source citations.
8. Implement insufficient-evidence handling.
9. Handle provider errors, timeouts, and malformed responses.
10. Record generation metadata.

Deliverables:
- Working RAG pipeline.
- LLM provider abstraction.
- Grounded response generation.
- Citation-enabled responses.

Acceptance criteria:
- Answers are generated from retrieved context.
- Citations point to actual retrieved document chunks.
- Unsupported questions can be declined.
- Provider failures do not crash the application.
- Responses follow a consistent schema.

## Phase 5 — API and application interface

**Objective:** Expose the knowledge assistant as a usable application.

Tasks:

1. Implement document upload endpoints.
2. Implement document listing and deletion.
3. Implement query endpoints.
4. Define request and response schemas.
5. Implement appropriate validation and error responses.
6. Generate API documentation through FastAPI.
7. Build the lightweight UI.
8. Connect the UI to the API.
9. Add basic loading and error states.
10. Test end-to-end user workflows.

Deliverables:
- Functional REST API.
- Lightweight application interface.
- End-to-end working knowledge assistant.

Acceptance criteria:
- A user can upload a supported document.
- The document can be indexed.
- The user can ask questions about the document.
- Answers include source references.
- Users can inspect the supporting passages.

## Phase 6 — Evaluation and quality assurance

**Objective:** Establish repeatable methods for assessing system quality.

Tasks:

1. Create a representative evaluation dataset.
2. Define expected answers and relevant source passages.
3. Implement retrieval evaluation.
4. Implement answer evaluation.
5. Implement citation validation.
6. Test insufficient-evidence scenarios.
7. Add regression tests.
8. Generate evaluation reports.
9. Track latency and token usage.

Initial metrics:
- Recall@k.
- Mean Reciprocal Rank.
- Answer correctness.
- Citation support.
- Groundedness.
- Abstention behaviour.
- Latency.
- Token consumption.

Deliverables:
- Evaluation dataset.
- Evaluation runner.
- Quality reports.
- Regression test suite.

Acceptance criteria:
- Evaluation runs can be repeated.
- Retrieval and generation are evaluated separately.
- Changes to prompts or retrieval configurations can be compared.
- Regressions can be identified.

## Phase 7 — Retrieval and generation improvements

**Objective:** Improve the quality and reliability of the system.

Tasks:

1. Experiment with alternative chunking strategies.
2. Introduce keyword-based retrieval.
3. Implement hybrid retrieval.
4. Introduce a reranking stage.
5. Improve metadata filtering.
6. Introduce prompt versioning.
7. Optimise context construction.
8. Improve citation validation.
9. Tune retrieval and generation parameters.
10. Compare changes against the established evaluation baseline.

Deliverables:
- Improved retrieval pipeline.
- Improved generation pipeline.
- Documented configuration choices.
- Comparative quality reports.

Acceptance criteria:
- Improvements are supported by evaluation results.
- Existing functionality remains intact.
- Performance and cost trade-offs are documented.

## Phase 8 — Guardrails, security and observability

**Objective:** Prepare the application for more realistic organisational use.

Tasks:

1. Introduce authentication.
2. Introduce user and role management.
3. Implement document-level access control.
4. Ensure retrieval respects user permissions.
5. Introduce prompt-injection protections.
6. Treat retrieved documents as untrusted input.
7. Add input validation and abuse protection.
8. Introduce structured request tracing.
9. Monitor API and LLM failures.
10. Track cost and performance.
11. Add operational health checks.
12. Test unauthorised access and data leakage scenarios.

Deliverables:
- Security controls.
- Access-controlled retrieval.
- Operational logging and monitoring.
- Security test suite.

Acceptance criteria:
- Users cannot retrieve documents outside their permissions.
- Malicious document instructions are not treated as trusted system instructions.
- Failures are traceable.
- Sensitive configuration is protected.
- Operational issues can be diagnosed.

## Phase 9 — Deployment and operational hardening

**Objective:** Package and deploy the application in a reproducible environment.

Tasks:

1. Create production-oriented Docker images.
2. Configure deployment settings.
3. Introduce database migration management.
4. Configure persistent storage.
5. Add backup and recovery procedures.
6. Configure monitoring and health checks.
7. Implement appropriate rate limits.
8. Review resource consumption.
9. Perform end-to-end deployment testing.
10. Document deployment and maintenance procedures.

Deliverables:
- Reproducible deployment.
- Deployment documentation.
- Operational checklist.
- Tested application environment.

---

# 6. Proposed Repository Structure

Start with a modular monolith rather than microservices.

The application should have clear internal boundaries, but its components should run as one backend service initially.

Suggested structure:

```text
enterprise-knowledge-assistant/
│
├── app/
│   ├── main.py
│   │
│   ├── api/
│   │   ├── routes/
│   │   │   ├── documents.py
│   │   │   ├── query.py
│   │   │   └── health.py
│   │   └── dependencies.py
│   │
│   ├── core/
│   │   ├── config.py
│   │   ├── logging.py
│   │   └── exceptions.py
│   │
│   ├── ingestion/
│   │   ├── loaders/
│   │   │   ├── pdf.py
│   │   │   ├── docx.py
│   │   │   ├── text.py
│   │   │   └── web.py
│   │   ├── extraction.py
│   │   └── service.py
│   │
│   ├── processing/
│   │   ├── normalizer.py
│   │   └── chunker.py
│   │
│   ├── embeddings/
│   │   ├── base.py
│   │   └── service.py
│   │
│   ├── storage/
│   │   ├── database.py
│   │   ├── models.py
│   │   ├── repositories/
│   │   └── migrations/
│   │
│   ├── retrieval/
│   │   ├── service.py
│   │   ├── vector_search.py
│   │   └── filters.py
│   │
│   ├── generation/
│   │   ├── providers/
│   │   │   ├── base.py
│   │   │   ├── openrouter.py
│   │   │   └── gemini.py
│   │   ├── prompts/
│   │   ├── service.py
│   │   └── schemas.py
│   │
│   ├── rag/
│   │   └── pipeline.py
│   │
│   ├── evaluation/
│   │   ├── datasets/
│   │   ├── metrics.py
│   │   └── runner.py
│   │
│   └── observability/
│       └── metrics.py
│
├── frontend/
│
├── tests/
│   ├── unit/
│   ├── integration/
│   └── e2e/
│
├── scripts/
│
├── data/
│   ├── uploads/
│   └── evaluation/
│
├── docs/
│   ├── architecture.md
│   ├── development-roadmap.md
│   └── decisions/
│
├── .env.example
├── .gitignore
├── Dockerfile
├── docker-compose.yml
├── pyproject.toml
└── README.md
```

This is a target structure, not a requirement to create every directory immediately. Directories should be introduced as their corresponding phases begin.

---

# 7. Core Data Models

The initial implementation should establish consistent data contracts.

### Document

Represents an ingested source document.

Suggested fields:
- `id`
- `filename`
- `source_type`
- `source_uri`
- `content_hash`
- `file_path`
- `status`
- `created_at`
- `updated_at`
- `metadata`

Possible statuses:
- `uploaded`
- `processing`
- `indexed`
- `failed`

### DocumentChunk

Represents a searchable segment of a document.

Suggested fields:
- `id`
- `document_id`
- `chunk_index`
- `content`
- `embedding`
- `page_number`
- `section`
- `metadata`
- `created_at`

### QueryRequest

Represents a user's query.

Suggested fields:
- `query`
- `top_k` (optional)
- `filters` (optional)

### QueryResponse

Represents the generated answer.

Suggested fields:
- `answer`
- `citations`
- `retrieved_chunks`
- `model`
- `usage`
- `latency_ms`

The exact API schemas should be refined during implementation. Avoid introducing unnecessary fields before there is a clear use case.

---

# 8. Development Workflow and Implementation Rules

Development will be carried out with chatgpt as the primary coding assistant.

The following rules should be followed throughout the project.

## 8.1 Work phase by phase

- Do not attempt to implement multiple major phases simultaneously.
- Complete the current phase's acceptance criteria before moving forward.
- Do not generate the entire repository in one response.
- Prefer small, reviewable implementation tasks.

## 8.2 Understand before implementing

Before writing code for a new module:
1. Explain its responsibility.
2. Explain its dependencies.
3. Identify its inputs and outputs.
4. Describe the proposed implementation.
5. Identify relevant edge cases.
6. Implement only after the design is clear.

## 8.3 Test every meaningful component

- Write unit tests for isolated logic.
- Write integration tests for database and external-service interactions.
- Test failure conditions, not only successful execution.
- Keep existing tests passing after modifications.
- Do not claim a feature works without running its relevant tests.

## 8.4 Avoid unnecessary complexity

Do not introduce:
- Microservices.
- Distributed queues.
- Kubernetes.
- Agent frameworks.
- Multiple vector databases.
- Complex orchestration frameworks.
- Premature caching layers.

These can be considered when actual requirements justify them.

## 8.5 Maintain documentation

Update the following whenever appropriate:
- README.
- Architecture documentation.
- Environment configuration examples.
- API documentation.
- Technical decision records.
- Phase completion notes.

## 8.6 Track technical decisions

Significant decisions should be recorded in `docs/decisions/`.

Examples:
- Why PostgreSQL + pgvector was selected.
- Why a particular embedding model was chosen.
- Why a specific chunking strategy was introduced.
- Why an LLM provider was selected.
- Why a retrieval strategy was changed.

Each decision should include the context, options considered, decision, and consequences.

---

# 9. Definition of the Initial MVP

The first complete MVP consists of Phases 0–5, with basic evaluation and operational logging introduced alongside the implementation.

The MVP should demonstrate the following end-to-end workflow:

1. Start the application locally.
2. Upload a supported document.
3. Extract its contents.
4. Split the content into chunks.
5. Generate embeddings.
6. Store chunks and embeddings in PostgreSQL + pgvector.
7. Submit a natural-language query.
8. Retrieve relevant chunks.
9. Pass the retrieved evidence to an LLM.
10. Generate a grounded answer.
11. Return citations referencing the original document.
12. Display the answer and sources through the API and lightweight UI.

It must also handle:
- Unsupported document formats.
- Extraction failures.
- Empty or irrelevant retrieval results.
- LLM provider failures.
- Questions without supporting evidence.
- Document deletion and re-indexing.

The MVP should be considered complete only when the complete workflow works reliably, not when the individual modules merely exist.

# 10. Initial Success Criteria

The initial system should satisfy the following:

1. It can ingest multiple supported document formats.
2. It can preserve document and chunk-level metadata.
3. It can store and retrieve vector embeddings persistently.
4. It can generate answers grounded in retrieved evidence.
5. It can provide inspectable source citations.
6. It can decline questions that cannot be answered from the available evidence.
7. It exposes functionality through a documented API.
8. It provides a basic usable interface.
9. It has automated tests for the core pipeline.
10. It produces useful logs for diagnosing failures.

The objective is to establish a reliable foundation that can be extended through subsequent development phases.

---

# 12. Immediate Starting Point

Do not begin implementing the entire application.

Start with Phase 0.

The first implementation task should be:

**Establish the project skeleton, development environment, PostgreSQL + pgvector integration, configuration management, logging, and a working FastAPI health endpoint.**

Once this foundation is tested and documented, proceed to document ingestion.

The first development milestone is complete when a fresh development environment can be set up by following the README and the application starts successfully without manual code modifications.

