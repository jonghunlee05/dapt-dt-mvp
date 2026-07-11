from uuid import UUID

from pydantic import BaseModel, Field


class PaperUploadResponse(BaseModel):
    paper_id: UUID = Field(description="Persistent paper record ID.")
    status: str = Field(description="Initial parse/ingestion status for the paper.")
    duplicate_of: UUID | None = Field(
        default=None,
        description="Existing paper ID when the uploaded PDF matches a known SHA-256 hash.",
    )
