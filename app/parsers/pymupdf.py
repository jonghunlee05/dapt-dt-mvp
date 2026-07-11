import re
from statistics import median
from typing import Any

from app.parsers.base import ParserError, ParserOutput
from app.schemas.document_ast import (
    BlockKind,
    BoundingBox,
    DocumentAST,
    DocumentMetadata,
    Equation,
    Figure,
    Reference,
    Section,
    SourceLocation,
    Table,
    TextBlock,
)


KNOWN_HEADINGS = {
    "abstract",
    "acknowledgements",
    "acknowledgments",
    "conclusion",
    "conclusions",
    "discussion",
    "experimental",
    "introduction",
    "materials and methods",
    "methods",
    "references",
    "results",
    "results and discussion",
}


class PyMuPDFParser:
    name = "pymupdf"

    def parse(self, pdf_bytes: bytes, filename: str) -> ParserOutput[DocumentAST]:
        try:
            import pymupdf
        except ImportError as exc:
            raise ParserError("PyMuPDF is not installed.") from exc

        try:
            with pymupdf.open(stream=pdf_bytes, filetype="pdf") as pdf:
                metadata = dict(pdf.metadata or {})
                records, image_records, table_records = self._read_pages(pdf)
                page_count = pdf.page_count
        except Exception as exc:
            raise ParserError(f"PyMuPDF conversion failed: {exc}") from exc

        if not records:
            raise ParserError("PyMuPDF returned no readable text blocks.")

        document = self._build_document(
            records=records,
            image_records=image_records,
            table_records=table_records,
            metadata=metadata,
            page_count=page_count,
        )
        return ParserOutput(
            parser_name=self.name,
            parser_version=getattr(pymupdf, "__version__", None),
            document=document,
        )

    @staticmethod
    def _read_pages(pdf: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
        records: list[dict[str, Any]] = []
        image_records: list[dict[str, Any]] = []
        table_records: list[dict[str, Any]] = []

        for page_index, page in enumerate(pdf):
            page_number = page_index + 1
            page_dict = page.get_text("dict", sort=True)
            for block in page_dict.get("blocks", []):
                bbox = block.get("bbox")
                if not bbox or len(bbox) != 4:
                    continue
                if block.get("type") == 1:
                    image_records.append({"page_number": page_number, "bbox": bbox})
                    continue
                if block.get("type") != 0:
                    continue

                lines: list[str] = []
                sizes: list[float] = []
                bold = False
                for line in block.get("lines", []):
                    line_text: list[str] = []
                    for span in line.get("spans", []):
                        span_text = str(span.get("text") or "")
                        if span_text:
                            line_text.append(span_text)
                        sizes.append(float(span.get("size") or 0))
                        bold = bold or bool(int(span.get("flags") or 0) & 16)
                    cleaned_line = "".join(line_text).strip()
                    if cleaned_line:
                        lines.append(cleaned_line)
                text = "\n".join(lines).strip()
                if text:
                    records.append(
                        {
                            "text": text,
                            "page_number": page_number,
                            "bbox": bbox,
                            "max_size": max(sizes, default=0),
                            "sizes": sizes,
                            "bold": bold,
                        }
                    )

            try:
                table_finder = page.find_tables()
                for table in table_finder.tables:
                    table_records.append(
                        {
                            "page_number": page_number,
                            "bbox": table.bbox,
                            "cells": [
                                ["" if value is None else str(value) for value in row]
                                for row in table.extract()
                            ],
                        }
                    )
            except Exception:
                # Table detection is best-effort in the fallback parser.
                continue

        return records, image_records, table_records

    @staticmethod
    def _build_document(
        records: list[dict[str, Any]],
        image_records: list[dict[str, Any]],
        table_records: list[dict[str, Any]],
        metadata: dict[str, Any],
        page_count: int,
    ) -> DocumentAST:
        all_sizes = [size for record in records for size in record["sizes"] if size > 0]
        body_size = median(all_sizes) if all_sizes else 10.0
        largest_first_page_size = max(
            (record["max_size"] for record in records if record["page_number"] == 1),
            default=body_size,
        )

        text_blocks: list[TextBlock] = []
        sections: list[Section] = []
        equations: list[Equation] = []
        references: list[Reference] = []
        current_section: Section | None = None
        abstract_parts: list[str] = []
        in_abstract = False
        in_references = False
        detected_title: str | None = None

        for record in records:
            text = " ".join(record["text"].split())
            source = _source(record["page_number"], record["bbox"])
            kind = _classify_block(
                text=text,
                record=record,
                body_size=body_size,
                largest_first_page_size=largest_first_page_size,
                title_already_found=detected_title is not None,
            )
            block_id = f"block-{len(text_blocks) + 1:05d}"
            section_id = current_section.id if current_section is not None else None

            if kind == BlockKind.HEADING:
                in_abstract = False
                current_section = Section(
                    id=f"section-{len(sections) + 1:04d}",
                    title=text,
                    level=1,
                    source=source,
                )
                sections.append(current_section)
                section_id = current_section.id
                heading = text.lower().rstrip(":")
                in_abstract = heading == "abstract"
                in_references = heading in {"references", "bibliography"}

            block = TextBlock(
                id=block_id,
                kind=kind,
                text=text,
                source=source,
                section_id=section_id,
            )
            text_blocks.append(block)
            if current_section is not None:
                current_section.block_ids.append(block.id)

            if kind == BlockKind.TITLE and detected_title is None:
                detected_title = text
            elif in_abstract and kind != BlockKind.HEADING:
                abstract_parts.append(text)

            if kind == BlockKind.EQUATION:
                equations.append(Equation(id=f"equation-{len(equations) + 1:04d}", text=text, source=source))
            if in_references and kind != BlockKind.HEADING:
                references.append(
                    Reference(
                        id=f"reference-{len(references) + 1:04d}",
                        text=text,
                        source=source,
                    )
                )

        figures = [
            Figure(
                id=f"figure-{index + 1:04d}",
                caption=_nearest_caption(record, text_blocks, prefix="figure"),
                source=_source(record["page_number"], record["bbox"]),
            )
            for index, record in enumerate(image_records)
        ]
        tables = [
            Table(
                id=f"table-{index + 1:04d}",
                caption=_nearest_caption(record, text_blocks, prefix="table"),
                cells=record["cells"],
                source=_source(record["page_number"], record["bbox"]),
            )
            for index, record in enumerate(table_records)
        ]

        metadata_title = " ".join(str(metadata.get("title") or "").split()) or None
        metadata_author = " ".join(str(metadata.get("author") or "").split())
        authors = [metadata_author] if metadata_author else []
        return DocumentAST(
            metadata=DocumentMetadata(
                title=metadata_title or detected_title,
                abstract="\n\n".join(abstract_parts) or None,
                authors=authors,
                page_count=max(page_count, 1),
            ),
            sections=sections,
            text_blocks=text_blocks,
            tables=tables,
            figures=figures,
            equations=equations,
            references=references,
        )


def _source(page_number: int, bbox: Any) -> SourceLocation:
    left, top, right, bottom = (float(value) for value in bbox)
    return SourceLocation(
        page_number=page_number,
        bounding_box=BoundingBox(
            left=left,
            top=top,
            right=right,
            bottom=bottom,
            coordinate_origin="TOPLEFT",
        ),
    )


def _classify_block(
    text: str,
    record: dict[str, Any],
    body_size: float,
    largest_first_page_size: float,
    title_already_found: bool,
) -> BlockKind:
    normalized = text.lower().strip().rstrip(":")
    if (
        not title_already_found
        and record["page_number"] == 1
        and record["max_size"] >= largest_first_page_size
        and record["max_size"] >= body_size * 1.25
        and len(text) <= 300
    ):
        return BlockKind.TITLE
    if normalized in KNOWN_HEADINGS or (
        record["bold"] and record["max_size"] >= body_size and len(text) <= 160
    ):
        return BlockKind.HEADING
    if re.match(r"^(figure|fig\.|table)\s*\d+", normalized):
        return BlockKind.CAPTION
    if len(text) <= 300 and "=" in text and re.search(r"[A-Za-z0-9]\s*=", text):
        return BlockKind.EQUATION
    if re.match(r"^(\u2022|-|\d+[.)])\s+", text):
        return BlockKind.LIST_ITEM
    return BlockKind.PARAGRAPH


def _nearest_caption(record: dict[str, Any], blocks: list[TextBlock], prefix: str) -> str | None:
    candidates = [
        block
        for block in blocks
        if block.source.page_number == record["page_number"]
        and block.kind == BlockKind.CAPTION
        and block.text.lower().startswith(prefix)
    ]
    if not candidates:
        return None
    record_bottom = float(record["bbox"][3])
    return min(
        candidates,
        key=lambda block: abs((block.source.bounding_box or BoundingBox(
            left=0,
            top=0,
            right=0,
            bottom=0,
        )).top - record_bottom),
    ).text
