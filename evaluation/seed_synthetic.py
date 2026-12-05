"""Index the domain-neutral synthetic evaluation documents into the local database."""

from pathlib import Path

from app.ingestion.service import IngestionService
from app.storage.database import SessionLocal, initialize_database

FIXTURE_DIR = Path(__file__).parent / "fixtures"


def main() -> None:
    initialize_database()
    ingestion = IngestionService()
    with SessionLocal() as session:
        for path in sorted(FIXTURE_DIR.iterdir()):
            if path.suffix.lower() not in {".txt", ".md"}:
                continue
            document = ingestion.ingest_file(session, path.name, path.read_bytes())
            print(f"Indexed {document.filename} ({document.id}, {len(document.chunks)} chunks)")


if __name__ == "__main__":
    main()
