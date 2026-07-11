import uuid
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class BlockKind(str, Enum):
    TITLE = "title"
    HEADING = "heading"
    PARAGRAPH = "paragraph"
    LIST_ITEM = "list_item"
    CAPTION = "caption"
    EQUATION = "equation"
    REFERENCE = "reference"
    OTHER = "other"


class BoundingBox(BaseModel):
    left: float
    top: float
    right: float
    bottom: float
    coordinate_origin: str | None = None


class SourceLocation(BaseModel):
    page_number: int = Field(ge=1)
    bounding_box: BoundingBox | None = None


class DocumentMetadata(BaseModel):
    title: str | None = None
    abstract: str | None = None
    authors: list[str] = Field(default_factory=list)
    language: str | None = None
    page_count: int = Field(ge=1)


class TextBlock(BaseModel):
    id: str
    kind: BlockKind
    text: str = Field(min_length=1)
    source: SourceLocation
    section_id: str | None = None


class Section(BaseModel):
    id: str
    title: str = Field(min_length=1)
    level: int = Field(default=1, ge=1)
    source: SourceLocation
    block_ids: list[str] = Field(default_factory=list)


class Table(BaseModel):
    id: str
    caption: str | None = None
    cells: list[list[str]] = Field(default_factory=list)
    source: SourceLocation


class Figure(BaseModel):
    id: str
    caption: str | None = None
    source: SourceLocation


class Equation(BaseModel):
    id: str
    text: str = Field(min_length=1)
    source: SourceLocation


class Reference(BaseModel):
    id: str
    text: str = Field(min_length=1)
    source: SourceLocation | None = None


class DocumentAST(BaseModel):
    schema_version: str = "0.1"
    metadata: DocumentMetadata
    sections: list[Section] = Field(default_factory=list)
    text_blocks: list[TextBlock] = Field(default_factory=list)
    tables: list[Table] = Field(default_factory=list)
    figures: list[Figure] = Field(default_factory=list)
    equations: list[Equation] = Field(default_factory=list)
    references: list[Reference] = Field(default_factory=list)


class ParserAttemptStatus(str, Enum):
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"


class ParserAttempt(BaseModel):
    parser_name: str
    parser_version: str | None = None
    status: ParserAttemptStatus
    duration_ms: float = Field(ge=0)
    warnings: list[str] = Field(default_factory=list)
    error: str | None = None


class ParserMetadata(BaseModel):
    fallback_used: bool = False
    attempts: list[ParserAttempt] = Field(default_factory=list)


class PaperParseResponse(BaseModel):
    paper_id: uuid.UUID
    document_ast_id: uuid.UUID
    status: str
    parser_name: str
    parser_version: str | None = None
    fallback_used: bool = False


class DocumentASTResponse(PaperParseResponse):
    document_ast: DocumentAST | None = None
    parser_attempts: list[ParserAttempt] = Field(default_factory=list)
    error: dict[str, Any] | None = None
