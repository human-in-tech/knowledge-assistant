# Railway Public Demo Deployment

**Status:** Public demo deployed at [https://web-production-766a8449.up.railway.app/](https://web-production-766a8449.up.railway.app/).
**Updated:** 2026-12-20
**Walkthrough:** [Watch the demo video](https://drive.google.com/file/d/1xCKHl9BmSCCgAWCRvgziiod3cbDeB9_X/view?usp=drive_link)

This guide records the Railway topology and operating procedure for the public demo. Confirm live service variables and resource settings in Railway before changing or redeploying the services.

## Service topology

Use one Railway project and environment with three services:

| Service | Visibility | Build | Purpose |
|---|---|---|---|
| `web` | Public domain | `Dockerfile.frontend` | Streamlit interface |
| `api` | Private network only | `Dockerfile` | FastAPI, retrieval, embeddings, query cap |
| `Postgres` | Private network only | Railway PostgreSQL | Persistent corpus, vectors, and daily quota |

The demo API remains in `APP_MODE=demo`; its API routes enforce read-only access. The Streamlit service communicates with the API over Railway's private network. Do not add a public domain to the API or database.

The deployed project uses Railway's Free plan. It includes up to three services, 0.5 GB RAM per service, and $5 of resource usage per month without a credit card. Services sleep when idle and stop when the monthly usage allowance is exhausted, so the app may take time to wake and is not always-on. Monitor project usage in Railway. See [Railway's Free plan](https://docs.railway.com/pricing/free-plan).

## Build and redeployment checks

- Publish only reviewed source files and the synthetic Fablepoint corpus.
- Never commit `.env`, API keys, database archives, uploads, local database files, or cached model weights. `.dockerignore` excludes environment files, local data, prior evaluation reports, and non-demo fixtures from image builds.
- The database must be created on Railway and seeded from the corpus files included in the API image. The local database is not the deployment database.
- The API loads `sentence-transformers/all-MiniLM-L6-v2`. Monitor its memory use against the active service limit. The Free plan currently allows 0.5 GB RAM per service; if memory approaches the limit, optimize or choose a larger service before redeployment.

## Repository service settings

Connect both `web` and `api` services to the same public GitHub repository and deployment branch.

For `api`:

- Dockerfile path: `Dockerfile`
- Private listening port: `8000`
- Health check path: `/health`
- Do not generate a public domain.

For `web`:

- Dockerfile path: `Dockerfile.frontend`
- Keep the web service's public domain as the only public entry point; the API and database should remain private.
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

## Deployed service health checks

1. Confirm API health returns `status=ok` and `database=connected`.
2. Confirm `/capabilities` returns `app_mode=demo` and `can_manage_documents=false`.
3. Confirm `/documents` contains the 12 synthetic documents and a query returns citations.
4. Confirm upload, URL ingest, delete, and re-index calls return HTTP 403.
5. Confirm API and PostgreSQL have no public domains; open only the Streamlit URL.
6. Test one query after idle sleep and inspect service memory and deployment logs.
7. Keep the application query cap below the provider's active quota and inspect provider usage after queries. Provider limits and model routing can change; use the provider dashboard for current values.

The public demo is unauthenticated and uses a shared daily quota. Keep synthetic documents only in its database. The local workspace and its database remain separate.
