import json
import re
from collections.abc import Iterator
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from app.llm.errors import StructuredOutputError


StructuredModel = TypeVar("StructuredModel", bound=BaseModel)

_FENCED_JSON = re.compile(
    r"^\s*```(?:json)?\s*(.*?)\s*```\s*$",
    flags=re.DOTALL | re.IGNORECASE,
)


def parse_structured_output(
    text: str,
    response_model: type[StructuredModel],
) -> StructuredModel:
    """Validate JSON output, repairing common local-model wrappers deterministically."""

    last_error: (json.JSONDecodeError | ValidationError | TypeError) | None = None
    for candidate in _json_candidates(text):
        try:
            payload = json.loads(candidate)
            return response_model.model_validate(payload)
        except (json.JSONDecodeError, ValidationError, TypeError) as exc:
            last_error = exc

    error_name = last_error.__class__.__name__ if last_error is not None else "NoJSONFound"
    raise StructuredOutputError(
        f"Provider output could not be validated as {response_model.__name__}: {error_name}."
    ) from last_error


def _json_candidates(text: str) -> Iterator[str]:
    stripped = text.strip()
    if not stripped:
        return

    yielded: set[str] = set()

    def emit(candidate: str) -> Iterator[str]:
        cleaned = candidate.strip()
        if cleaned and cleaned not in yielded:
            yielded.add(cleaned)
            yield cleaned

    yield from emit(stripped)

    fenced = _FENCED_JSON.match(stripped)
    if fenced:
        yield from emit(fenced.group(1))

    decoder = json.JSONDecoder()
    for index, character in enumerate(stripped):
        if character not in "[{":
            continue
        try:
            _, end = decoder.raw_decode(stripped[index:])
        except json.JSONDecodeError:
            continue
        yield from emit(stripped[index : index + end])
