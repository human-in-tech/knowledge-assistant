# Fablepoint Comics Synthetic Demo Corpus

This folder contains a self-contained, fictional comic-publisher operations corpus for the Knowledge Assistant. Fablepoint Comics, its staff, titles, dates, workflows, and policies are invented. This material is not documentation from Marvel or any real publisher.

## Contents

The documents folder contains 12 ingestible source files: three searchable PDFs, three DOCX files, three Markdown files, and three plain-text files. The PDF files contain selectable text. DOCX content is stored as paragraphs so the current loader can extract it reliably.

The demo_questions.md file contains 20 copy-ready prompts, expected answers, and exact evidence passages. It includes direct and exact-detail lookups, cross-document scenarios, comparisons, two intentionally unsupported questions, and two prompt-injection demonstrations.

## Ingest the documents without the frontend

Start PostgreSQL from the project root, activate the project's Python environment, and run the API's directory importer from the project root.

First preview what will be imported:

    python -m app.ingestion.import_directory "evaluation/fixtures/fablepoint_comics_demo/documents"

Then index the files:

    python -m app.ingestion.import_directory "evaluation/fixtures/fablepoint_comics_demo/documents" --apply

The first command is a dry run. The second extracts, chunks, embeds, and stores each supported source document. The importer stores UUID-named source copies under the configured upload directory; it does not modify the originals in this corpus folder.

Use an isolated database for the public demo and set `APP_MODE=demo`. The local workspace can also be seeded from this corpus, but it must use a separate database so local changes cannot affect the public demo. The corpus is separate from the consultancy benchmark data. The application API is read-only in demo mode; run the folder importer only as an explicit setup step before exposing the demo.

## Regenerate the files

Run:

    python generate_corpus.py

The generator uses only Python's standard library. It rewrites the 12 source files and this folder's demo_questions.md. Do not place unrelated files in documents before regenerating.
