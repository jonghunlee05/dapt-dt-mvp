from collections.abc import Callable
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from tempfile import NamedTemporaryFile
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


DoclingConverter = Callable[
    [bytes, str],
    tuple[dict[str, Any], str | None, list[str]],
]


class DoclingParser:
    name = "docling"

    def __init__(self, converter: DoclingConverter | None = None) -> None:
        self._converter = converter or self._convert_with_docling

    def parse(self, pdf_bytes: bytes, filename: str) -> ParserOutput[DocumentAST]:
        try:
            raw_document, parser_version, conversion_warnings = self._converter(
                pdf_bytes,
                filename,
            )
            document, warnings = self._normalize(raw_document)
        except ParserError:
            raise
        except Exception as exc:
            raise ParserError(f"Docling conversion failed: {exc}") from exc

        if not document.text_blocks:
            raise ParserError("Docling returned no text blocks with page provenance.")

        return ParserOutput(
            parser_name=self.name,
            parser_version=parser_version,
            document=document,
            warnings=tuple([*conversion_warnings, *warnings]),
        )

    @staticmethod
    def _convert_with_docling(
        pdf_bytes: bytes,
        filename: str,
    ) -> tuple[dict[str, Any], str | None, list[str]]:
        try:
            from docling.datamodel.base_models import InputFormat
            from docling.datamodel.pipeline_options import PdfPipelineOptions
            from docling.document_converter import DocumentConverter, PdfFormatOption
        except ImportError as exc:
            raise ParserError("Docling is not installed.") from exc

        pipeline_options = PdfPipelineOptions()
        pipeline_options.do_ocr = False
        pipeline_options.table_structure_options.do_cell_matching = False
        converter = DocumentConverter(
            format_options={
                InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options),
            }
        )
        suffix = Path(filename).suffix or ".pdf"
        with NamedTemporaryFile(suffix=suffix) as source_file:
            source_file.write(pdf_bytes)
            source_file.flush()
            result = converter.convert(source_file.name)

        try:
            parser_version = version("docling")
        except PackageNotFoundError:
            parser_version = None
        raw_document = result.document.export_to_dict()
        warnings = _refine_table_text_from_pdf(raw_document, pdf_bytes)
        return raw_document, parser_version, warnings

    def _normalize(self, raw_document: dict[str, Any]) -> tuple[DocumentAST, list[str]]:
        warnings: list[str] = []
        text_items = raw_document.get("texts") or []
        text_blocks: list[TextBlock] = []
        sections: list[Section] = []
        equations: list[Equation] = []
        references: list[Reference] = []
        authors: list[str] = []
        title: str | None = None
        abstract_parts: list[str] = []
        current_section: Section | None = None
        in_abstract = False
        in_references = False

        for index, item in enumerate(text_items):
            if not isinstance(item, dict):
                continue
            text = _clean_text(item.get("text") or item.get("orig"))
            if not text:
                continue
            source = _source_location(item)
            if source is None:
                warnings.append(f"Skipped text item {index} because it has no page provenance.")
                continue

            label = str(item.get("label") or "text").lower()
            if label in {"page_header", "page_footer"}:
                continue
            kind = _block_kind(label)
            block_id = f"block-{len(text_blocks) + 1:05d}"
            section_id = current_section.id if current_section is not None else None

            if kind == BlockKind.HEADING:
                if in_abstract:
                    in_abstract = False
                level = _positive_int(item.get("level"), default=1)
                current_section = Section(
                    id=f"section-{len(sections) + 1:04d}",
                    title=text,
                    level=level,
                    source=source,
                )
                sections.append(current_section)
                section_id = current_section.id
                normalized_heading = text.strip().lower().rstrip(":")
                in_abstract = normalized_heading == "abstract"
                in_references = normalized_heading in {"references", "bibliography"}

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

            if kind == BlockKind.TITLE and title is None:
                title = text
            elif label in {"author", "authors"}:
                authors.append(text)
            elif in_abstract and kind != BlockKind.HEADING:
                abstract_parts.append(text)

            if kind == BlockKind.EQUATION:
                equations.append(
                    Equation(id=f"equation-{len(equations) + 1:04d}", text=text, source=source)
                )
            if kind == BlockKind.REFERENCE or (
                in_references and kind not in {BlockKind.HEADING, BlockKind.CAPTION}
            ):
                references.append(
                    Reference(
                        id=f"reference-{len(references) + 1:04d}",
                        text=text,
                        source=source,
                    )
                )

        tables = self._tables(raw_document, text_items, warnings)
        figures = self._figures(raw_document, text_items, warnings)
        page_count = _page_count(raw_document, text_blocks, tables, figures)
        document = DocumentAST(
            metadata=DocumentMetadata(
                title=title,
                abstract="\n\n".join(abstract_parts) or None,
                authors=_deduplicate(authors),
                page_count=page_count,
            ),
            sections=sections,
            text_blocks=text_blocks,
            tables=tables,
            figures=figures,
            equations=equations,
            references=references,
        )
        return document, warnings

    @staticmethod
    def _tables(
        raw_document: dict[str, Any],
        text_items: list[Any],
        warnings: list[str],
    ) -> list[Table]:
        tables: list[Table] = []
        used_caption_indexes: set[int] = set()
        for index, item in enumerate(raw_document.get("tables") or []):
            if not isinstance(item, dict):
                continue
            source = _source_location(item)
            if source is None:
                warnings.append(f"Skipped table {index} because it has no page provenance.")
                continue
            tables.append(
                Table(
                    id=f"table-{len(tables) + 1:04d}",
                    caption=_table_caption(item, text_items, used_caption_indexes),
                    cells=_table_cells(item),
                    source=source,
                )
            )
        return tables

    @staticmethod
    def _figures(
        raw_document: dict[str, Any],
        text_items: list[Any],
        warnings: list[str],
    ) -> list[Figure]:
        figures: list[Figure] = []
        for index, item in enumerate(raw_document.get("pictures") or []):
            if not isinstance(item, dict):
                continue
            source = _source_location(item)
            if source is None:
                warnings.append(f"Skipped figure {index} because it has no page provenance.")
                continue
            figures.append(
                Figure(
                    id=f"figure-{len(figures) + 1:04d}",
                    caption=_caption(item, text_items),
                    source=source,
                )
            )
        return figures


def _clean_text(value: Any) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split())


def _block_kind(label: str) -> BlockKind:
    return {
        "title": BlockKind.TITLE,
        "section_header": BlockKind.HEADING,
        "heading": BlockKind.HEADING,
        "list_item": BlockKind.LIST_ITEM,
        "caption": BlockKind.CAPTION,
        "formula": BlockKind.EQUATION,
        "equation": BlockKind.EQUATION,
        "reference": BlockKind.REFERENCE,
    }.get(label, BlockKind.PARAGRAPH)


def _source_location(item: dict[str, Any]) -> SourceLocation | None:
    provenance = item.get("prov") or item.get("provenance") or []
    if isinstance(provenance, dict):
        provenance = [provenance]
    if not provenance or not isinstance(provenance[0], dict):
        return None
    source = provenance[0]
    page_number = _positive_int(source.get("page_no") or source.get("page_number"), default=0)
    if page_number < 1:
        return None

    bbox_data = source.get("bbox")
    bounding_box: BoundingBox | None = None
    if isinstance(bbox_data, dict):
        left = bbox_data.get("l", bbox_data.get("left"))
        top = bbox_data.get("t", bbox_data.get("top"))
        right = bbox_data.get("r", bbox_data.get("right"))
        bottom = bbox_data.get("b", bbox_data.get("bottom"))
        if all(value is not None for value in (left, top, right, bottom)):
            bounding_box = BoundingBox(
                left=float(left),
                top=float(top),
                right=float(right),
                bottom=float(bottom),
                coordinate_origin=str(
                    bbox_data.get("coord_origin") or bbox_data.get("coordinate_origin") or ""
                )
                or None,
            )
    return SourceLocation(page_number=page_number, bounding_box=bounding_box)


def _caption(item: dict[str, Any], text_items: list[Any]) -> str | None:
    captions = item.get("captions") or []
    values: list[str] = []
    for caption in captions:
        reference = caption.get("$ref") if isinstance(caption, dict) else caption
        if not isinstance(reference, str):
            continue
        try:
            index = int(reference.rsplit("/", 1)[-1])
            text_item = text_items[index]
        except (IndexError, TypeError, ValueError):
            continue
        if isinstance(text_item, dict):
            text = _clean_text(text_item.get("text") or text_item.get("orig"))
            if text:
                values.append(text)
    return " ".join(values) or None


def _table_caption(
    item: dict[str, Any],
    text_items: list[Any],
    used_caption_indexes: set[int],
) -> str | None:
    referenced_caption = _caption(item, text_items)
    if referenced_caption is not None:
        return referenced_caption

    table_source = _source_location(item)
    if table_source is None or table_source.bounding_box is None:
        return None

    candidates: list[tuple[float, int, str]] = []
    for index, text_item in enumerate(text_items):
        if index in used_caption_indexes or not isinstance(text_item, dict):
            continue
        if str(text_item.get("label") or "").lower() != "caption":
            continue
        text = _clean_text(text_item.get("text") or text_item.get("orig"))
        if not text.lower().startswith("table"):
            continue
        caption_source = _source_location(text_item)
        if (
            caption_source is None
            or caption_source.page_number != table_source.page_number
            or caption_source.bounding_box is None
        ):
            continue
        if not _same_coordinate_origin(
            table_source.bounding_box,
            caption_source.bounding_box,
        ):
            continue
        if (
            _horizontal_overlap(
                table_source.bounding_box,
                caption_source.bounding_box,
            )
            <= 0
        ):
            continue
        distance = _vertical_gap(
            table_source.bounding_box,
            caption_source.bounding_box,
        )
        if distance <= 72:
            candidates.append((distance, index, text))

    if not candidates:
        return None
    _, caption_index, caption_text = min(candidates)
    used_caption_indexes.add(caption_index)
    return caption_text


def _same_coordinate_origin(first: BoundingBox, second: BoundingBox) -> bool:
    if not first.coordinate_origin or not second.coordinate_origin:
        return True
    return first.coordinate_origin.upper() == second.coordinate_origin.upper()


def _horizontal_overlap(first: BoundingBox, second: BoundingBox) -> float:
    return max(0.0, min(first.right, second.right) - max(first.left, second.left))


def _vertical_gap(first: BoundingBox, second: BoundingBox) -> float:
    first_low, first_high = sorted((first.top, first.bottom))
    second_low, second_high = sorted((second.top, second.bottom))
    if first_high < second_low:
        return second_low - first_high
    if second_high < first_low:
        return first_low - second_high
    return 0.0


def _refine_table_text_from_pdf(
    raw_document: dict[str, Any],
    pdf_bytes: bytes,
) -> list[str]:
    tables = [item for item in raw_document.get("tables") or [] if isinstance(item, dict)]
    table_captions = [
        item
        for item in raw_document.get("texts") or []
        if isinstance(item, dict)
        and str(item.get("label") or "").lower() == "caption"
        and _clean_text(item.get("text") or item.get("orig")).lower().startswith("table")
    ]
    if not tables and not table_captions:
        return []

    try:
        import pymupdf

        with pymupdf.open(stream=pdf_bytes, filetype="pdf") as pdf:
            words_by_page: dict[int, list[Any]] = {}

            def page_words(page_number: int) -> tuple[list[Any], float] | None:
                if page_number < 1 or page_number > pdf.page_count:
                    return None
                page = pdf[page_number - 1]
                if page_number not in words_by_page:
                    words_by_page[page_number] = page.get_text("words", sort=True)
                return words_by_page[page_number], float(page.rect.height)

            for table in tables:
                source = _raw_source(table)
                if source is None:
                    continue
                page_number, _ = source
                page_data = page_words(page_number)
                if page_data is None:
                    continue
                words, page_height = page_data
                for cell in (table.get("data") or {}).get("table_cells") or []:
                    if not isinstance(cell, dict):
                        continue
                    native_text = _native_text_in_bbox(
                        words,
                        cell.get("bbox"),
                        page_height,
                    )
                    if native_text:
                        cell["text"] = native_text

            for caption in table_captions:
                source = _raw_source(caption)
                if source is None:
                    continue
                page_number, bbox = source
                page_data = page_words(page_number)
                if page_data is None:
                    continue
                words, page_height = page_data
                native_text = _native_text_in_bbox(words, bbox, page_height)
                if native_text.lower().startswith("table"):
                    caption["text"] = native_text
    except Exception as exc:
        return [f"Native PDF table text refinement was unavailable; retained Docling text: {exc}"]
    return []


def _raw_source(item: dict[str, Any]) -> tuple[int, dict[str, Any]] | None:
    provenance = item.get("prov") or item.get("provenance") or []
    if isinstance(provenance, dict):
        provenance = [provenance]
    if not provenance or not isinstance(provenance[0], dict):
        return None
    source = provenance[0]
    page_number = _positive_int(source.get("page_no") or source.get("page_number"), 0)
    bbox = source.get("bbox")
    if page_number < 1 or not isinstance(bbox, dict):
        return None
    return page_number, bbox


def _native_text_in_bbox(
    words: list[Any],
    bbox: Any,
    page_height: float,
) -> str:
    normalized_bbox = _top_left_bbox(bbox, page_height)
    if normalized_bbox is None:
        return ""
    left, top, right, bottom = normalized_bbox
    selected = [
        word
        for word in words
        if len(word) >= 8
        and left <= (float(word[0]) + float(word[2])) / 2 <= right
        and top <= (float(word[1]) + float(word[3])) / 2 <= bottom
    ]
    selected.sort(key=lambda word: (word[5], word[6], word[7]))
    return _clean_text(" ".join(str(word[4]) for word in selected))


def _top_left_bbox(
    bbox: Any,
    page_height: float,
) -> tuple[float, float, float, float] | None:
    if not isinstance(bbox, dict):
        return None
    left = bbox.get("l", bbox.get("left"))
    top = bbox.get("t", bbox.get("top"))
    right = bbox.get("r", bbox.get("right"))
    bottom = bbox.get("b", bbox.get("bottom"))
    if any(value is None for value in (left, top, right, bottom)):
        return None
    left_value, right_value = sorted((float(left), float(right)))
    top_value = float(top)
    bottom_value = float(bottom)
    origin = str(bbox.get("coord_origin") or bbox.get("coordinate_origin") or "").upper()
    if origin == "BOTTOMLEFT":
        top_value = page_height - top_value
        bottom_value = page_height - bottom_value
    top_value, bottom_value = sorted((top_value, bottom_value))
    return left_value, top_value, right_value, bottom_value


def _table_cells(item: dict[str, Any]) -> list[list[str]]:
    raw_cells = (item.get("data") or {}).get("table_cells") or []
    if not raw_cells:
        return []
    row_count = max(_positive_int(cell.get("end_row_offset_idx"), 1) for cell in raw_cells)
    column_count = max(_positive_int(cell.get("end_col_offset_idx"), 1) for cell in raw_cells)
    matrix = [["" for _ in range(column_count)] for _ in range(row_count)]
    for cell in raw_cells:
        row = max(_positive_int(cell.get("start_row_offset_idx"), 0), 0)
        column = max(_positive_int(cell.get("start_col_offset_idx"), 0), 0)
        if row < row_count and column < column_count:
            matrix[row][column] = _clean_text(cell.get("text"))
    return matrix


def _page_count(
    raw_document: dict[str, Any],
    text_blocks: list[TextBlock],
    tables: list[Table],
    figures: list[Figure],
) -> int:
    pages = raw_document.get("pages") or {}
    if isinstance(pages, (dict, list)) and len(pages) > 0:
        return len(pages)
    page_numbers = [block.source.page_number for block in text_blocks]
    page_numbers.extend(table.source.page_number for table in tables)
    page_numbers.extend(figure.source.page_number for figure in figures)
    return max(page_numbers, default=1)


def _positive_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _deduplicate(values: list[str]) -> list[str]:
    return list(dict.fromkeys(value for value in values if value))
