from dataclasses import dataclass, field
from typing import Generic, TypeVar


ParsedDocument = TypeVar("ParsedDocument")


class ParserError(RuntimeError):
    """Raised when a parser cannot produce a usable document result."""


@dataclass(frozen=True)
class ParserOutput(Generic[ParsedDocument]):
    parser_name: str
    parser_version: str | None
    document: ParsedDocument
    warnings: tuple[str, ...] = field(default_factory=tuple)
