from enum import Enum

from pydantic import BaseModel, Field, model_validator


class SectionLabel(str, Enum):
    METHODOLOGY = "methodology"
    MATERIALS = "materials"
    RESULTS = "results"
    AMBIGUOUS = "ambiguous"
    UNSUPPORTED = "unsupported"


class ClassificationMethod(str, Enum):
    RULE = "rule"
    LLM = "llm"
    UNCLASSIFIED = "unclassified"


class PageRange(BaseModel):
    start: int = Field(ge=1)
    end: int = Field(ge=1)

    @model_validator(mode="after")
    def validate_order(self) -> "PageRange":
        if self.end < self.start:
            raise ValueError("Page range end must not precede its start.")
        return self


class SectionClassification(BaseModel):
    section_id: str = Field(min_length=1)
    heading: str = Field(min_length=1)
    label: SectionLabel
    confidence: float = Field(ge=0, le=1)
    page_range: PageRange
    text: str = Field(min_length=1)
    classification_method: ClassificationMethod
    reason: str = Field(min_length=1)
