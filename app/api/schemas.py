from pydantic import BaseModel, Field, field_validator


class URLIngestRequest(BaseModel):
    url: str


class QueryRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    top_k: int | None = Field(default=None, ge=1, le=20)
    document_ids: list[str] | None = Field(default=None, min_length=1, max_length=100)

    @field_validator("query")
    @classmethod
    def query_must_contain_non_whitespace(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Query must contain non-whitespace characters")
        return value.strip()

    @field_validator("document_ids")
    @classmethod
    def document_ids_must_be_nonblank_and_unique(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        if any(not value.strip() for value in values):
            raise ValueError("Document IDs must not be blank")
        return list(dict.fromkeys(value.strip() for value in values))


class DocumentSummary(BaseModel):
    id: str
    filename: str
    source_type: str
    source_uri: str
    status: str
    created_at: str
