# Railway Public Demo Deployment

**Status:** Deployment preparation only. No service has been published.
**Updated:** 2026-12-19

## Target topology

Use one Railway project and environment with three services:

| Service | Visibility | Build | Purpose |
|---|---|---|---|
| `web` | Public domain | `Dockerfile.frontend` | Streamlit interface |
| `api` | Private network only | `Dockerfile` | FastAPI, retrieval, embeddings, query cap |
| `Postgres` | Private network only | Railway PostgreSQL | Persistent corpus, vectors, and daily quota |

The demo API remains in `APP_MODE=demo`; its API routes enforce read-only access. The Streamlit service communicates with the API over Railway's private network. Do not add a public domain to the API or database.

Railway's Free plan currently provides up to three services, 0.5 GB RAM per service, and $5 of monthly usage without a credit card. Services sleep when idle and stop when the included usage is exhausted. This is a $0 capped demo, not an always-on service with an uptime guarantee. See [Railway's Free plan](https://docs.railway.com/pricing/free-plan).

## Release preflight

- Publish only reviewed source files and the synthetic Fablepoint corpus.
- Never commit `.env`, API keys, database archives, uploads, local database files, or cached model weights. `.dockerignore` excludes environment files, local data, prior evaluation reports, and non-demo fixtures from image builds.
- The database must be created on Railway and seeded from the corpus files included in the API image. The local database is not the deployment database.
- The API loads `sentence-transformers/all-MiniLM-L6-v2`. Its memory use must be checked against Railway's 0.5 GB service limit before public launch. If the API exceeds this limit, stop and choose a zero-cost-compatible optimization or another host before publishing.

## Repository service settings

Connect both `web` and `api` services to the same public GitHub repository and deployment branch.

For `api`:

- Dockerfile path: `Dockerfile`
- Private listening port: `8000`
- Health check path: `/health`
- Do not generate a public domain.

For `web`:

- Dockerfile path: `Dockerfile.frontend`
- Generate a Railway public domain after the service is configured.
- Health check path: `/_stcore/health`

Railway supports a per-service Dockerfile path through `RAILWAY_DOCKERFILE_PATH`. Private services can be reached using their `*.railway.internal` name and listening port. See [Dockerfile configuration](https://docs.railway.com/builds/dockerfiles) and [private networking](https://docs.railway.com/networking/private-networking).

## Environment variables

Set variables in Railway's service Variables screens. Do not upload `.env` as a file or paste secrets into GitHub.

| Service | Variable | Value |
|---|---|---|
| `api` | `APP_MODE` | `demo` |
| `api` | `PORT` | `8000` |
| `api` | `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` (adjust the service name if renamed) |
| `api` | `LLM_PROVIDER` | `openrouter` |
| `api` | `OPENROUTER_API_KEY` | Add the key directly in Railway; treat it as a secret |
| `api` | `OPENROUTER_MODEL` | `nvidia/nemotron-3.5-lightning:free` |
| `api` | `OPENROUTER_REASONING_ENABLED` | `false` |
| `api` | `DEMO_DAILY_QUERY_LIMIT` | `40` initially; lower if a query makes multiple provider requests |
| `api` | `EMBEDDING_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` |
| `api` | `EMBEDDING_DIMENSIONS` | `384` |
| `api` | `UPLOAD_DIR` | `/tmp/knowledge-assistant-uploads` |
| `web` | `APP_MODE` | `demo` |
| `web` | `API_URL` | `http://${{api.RAILWAY_PRIVATE_DOMAIN}}:8000` |

The database service must support and enable `pgvector` (`CREATE EXTENSION vector`). Railway's current PostgreSQL service documentation lists pgvector as a supported extension. Keep PostgreSQL private and use its internal `DATABASE_URL` reference. See [Railway PostgreSQL](https://docs.railway.com/databases/postgresql) and [Railway variables](https://docs.railway.com/variables).

## First-time corpus seed

After the API and PostgreSQL are running, seed the synthetic corpus once from inside the deployed API container, so the database stays private:

```sh
railway ssh --service api -- python -m app.ingestion.import_directory /workspace/data/demo-corpus --apply
```

This imports the 12 synthetic source files packaged in the API image and uses the same local embedding model as the development corpus. Check the command's manifest for 12 indexed files and no failures. Do not run this as an every-deploy pre-deploy command; routine deployments should not reprocess or overwrite the corpus.

Railway's `railway ssh` command requires the Railway CLI, an authenticated account, and a registered SSH key. See [Railway SSH](https://docs.railway.com/cli/ssh).

## Launch checklist

1. Confirm API health returns `status=ok` and `database=connected`.
2. Confirm `/capabilities` returns `app_mode=demo` and `can_manage_documents=false`.
3. Confirm `/documents` contains the 12 synthetic documents and a query returns citations.
4. Confirm upload, URL ingest, delete, and re-index calls return HTTP 403.
5. Confirm API and PostgreSQL have no public domains; open only the Streamlit URL.
6. Test one query after idle sleep and inspect service memory and deployment logs.
7. Keep OpenRouter on free-only model routing. A free OpenRouter account currently has a 50-request daily limit; the application's 40-attempt cap is safe only if each visitor query maps to one provider request. Failed provider calls may still consume provider quota. See [OpenRouter pricing and limits](https://openrouter.ai/pricing).

The public demo is unauthenticated and uses a shared daily quota. Keep synthetic documents only in its database. The local workspace and its database remain separate.
