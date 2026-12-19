from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


settings = get_settings()
database_url = settings.database_url
if database_url.startswith("postgres://"):
    database_url = f"postgresql://{database_url.removeprefix('postgres://')}"
parsed_database_url = make_url(database_url)
if parsed_database_url.drivername == "postgresql":
    parsed_database_url = parsed_database_url.set(drivername="postgresql+psycopg")
engine = create_engine(parsed_database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def initialize_database() -> None:
    from app.storage import models  # noqa: F401

    with engine.begin() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        Base.metadata.create_all(connection)


def get_session():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
