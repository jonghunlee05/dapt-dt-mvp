import httpx
import pytest

from app.parsers.base import ParserError
from app.parsers.docling import DoclingParser, _refine_table_text_from_pdf
from app.parsers.grobid import GrobidParser
from app.parsers.pymupdf import PyMuPDFParser


def provenance(page_number: int, top: float) -> list[dict]:
    return [
        {
            "page_no": page_number,
            "bbox": {
                "l": 10,
                "t": top,
                "r": 500,
                "b": top + 20,
                "coord_origin": "TOPLEFT",
            },
        }
    ]


def boxed_provenance(
    page_number: int,
    left: float,
    top: float,
    right: float,
    bottom: float,
) -> list[dict]:
    return [
        {
            "page_no": page_number,
            "bbox": {
                "l": left,
                "t": top,
                "r": right,
                "b": bottom,
                "coord_origin": "TOPLEFT",
            },
        }
    ]


def table_cell(
    row: int,
    column: int,
    text: str,
    bbox: tuple[float, float, float, float],
) -> dict:
    left, top, right, bottom = bbox
    return {
        "start_row_offset_idx": row,
        "end_row_offset_idx": row + 1,
        "start_col_offset_idx": column,
        "end_col_offset_idx": column + 1,
        "text": text,
        "bbox": {
            "l": left,
            "t": top,
            "r": right,
            "b": bottom,
            "coord_origin": "TOPLEFT",
        },
    }


def test_docling_normalizes_layout_content_and_provenance() -> None:
    raw_document = {
        "pages": {"1": {}, "2": {}},
        "texts": [
            {"label": "title", "text": "Battery Performance Study", "prov": provenance(1, 10)},
            {"label": "section_header", "text": "Abstract", "level": 1, "prov": provenance(1, 40)},
            {"label": "text", "text": "A concise battery abstract.", "prov": provenance(1, 70)},
            {"label": "section_header", "text": "Results", "level": 1, "prov": provenance(2, 10)},
            {"label": "text", "text": "Capacity reached 165 mAh/g.", "prov": provenance(2, 40)},
            {"label": "caption", "text": "Table 1. Cycling results", "prov": provenance(2, 70)},
            {"label": "formula", "text": "Q = I * t", "prov": provenance(2, 100)},
            {
                "label": "section_header",
                "text": "References",
                "level": 1,
                "prov": provenance(2, 130),
            },
            {
                "label": "reference",
                "text": "Lee et al. Battery Journal.",
                "prov": provenance(2, 160),
            },
        ],
        "tables": [
            {
                "prov": provenance(2, 190),
                "captions": [{"$ref": "#/texts/5"}],
                "data": {
                    "table_cells": [
                        {
                            "start_row_offset_idx": 0,
                            "end_row_offset_idx": 1,
                            "start_col_offset_idx": 0,
                            "end_col_offset_idx": 1,
                            "text": "Cycle",
                        },
                        {
                            "start_row_offset_idx": 0,
                            "end_row_offset_idx": 1,
                            "start_col_offset_idx": 1,
                            "end_col_offset_idx": 2,
                            "text": "Capacity",
                        },
                    ]
                },
            }
        ],
        "pictures": [
            {
                "prov": provenance(2, 250),
                "captions": [{"$ref": "#/texts/5"}],
            }
        ],
    }
    parser = DoclingParser(converter=lambda pdf, name: (raw_document, "test-version", []))

    result = parser.parse(b"%PDF-test", "battery.pdf")

    document = result.document
    assert result.parser_version == "test-version"
    assert document.metadata.title == "Battery Performance Study"
    assert document.metadata.abstract == "A concise battery abstract."
    assert document.metadata.page_count == 2
    assert [section.title for section in document.sections] == ["Abstract", "Results", "References"]
    assert document.tables[0].caption == "Table 1. Cycling results"
    assert document.tables[0].cells == [["Cycle", "Capacity"]]
    assert document.figures[0].caption == "Table 1. Cycling results"
    assert document.equations[0].text == "Q = I * t"
    assert document.references[0].text == "Lee et al. Battery Journal."
    assert all(block.source.page_number >= 1 for block in document.text_blocks)


def test_docling_skips_text_without_page_provenance() -> None:
    raw_document = {
        "pages": {"1": {}},
        "texts": [
            {"label": "title", "text": "Battery Paper", "prov": provenance(1, 10)},
            {"label": "text", "text": "No source"},
        ],
    }
    parser = DoclingParser(converter=lambda pdf, name: (raw_document, "test-version", []))

    result = parser.parse(b"%PDF-test", "battery.pdf")

    assert [block.text for block in result.document.text_blocks] == ["Battery Paper"]
    assert "no page provenance" in result.warnings[0]


def test_docling_refines_table_cells_and_recovers_nearby_caption() -> None:
    pymupdf = pytest.importorskip("pymupdf")
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "Table 1. Cycling results", fontsize=11)
    page.insert_text((72, 110), "Temperature", fontsize=11)
    page.insert_text((180, 110), "Capacity", fontsize=11)
    page.insert_text((72, 135), "160", fontsize=11)
    page.insert_text((180, 135), "1.341", fontsize=11)
    page.insert_text((72, 160), "180", fontsize=11)
    page.insert_text((180, 160), "1.226", fontsize=11)
    pdf_bytes = pdf.tobytes()
    pdf.close()

    raw_document = {
        "pages": {"1": {}},
        "texts": [
            {
                "label": "caption",
                "text": "Table 1. Cycling results Table 1. Cycling results",
                "prov": boxed_provenance(1, 60, 55, 300, 80),
            }
        ],
        "tables": [
            {
                "prov": boxed_provenance(1, 60, 90, 260, 175),
                "captions": [],
                "data": {
                    "table_cells": [
                        table_cell(0, 0, "junk Temperature", (60, 90, 155, 118)),
                        table_cell(0, 1, "junk Capacity", (160, 90, 260, 118)),
                        table_cell(1, 0, "Temperature 160", (60, 118, 155, 143)),
                        table_cell(1, 1, "Capacity 1.341", (160, 118, 260, 143)),
                        table_cell(2, 0, "160 180", (60, 143, 155, 168)),
                        table_cell(2, 1, "1.341 1.226", (160, 143, 260, 168)),
                    ]
                },
            }
        ],
    }

    warnings = _refine_table_text_from_pdf(raw_document, pdf_bytes)
    parser = DoclingParser(converter=lambda pdf, name: (raw_document, "test-version", []))
    table = parser.parse(pdf_bytes, "battery.pdf").document.tables[0]

    assert warnings == []
    assert table.caption == "Table 1. Cycling results"
    assert table.cells == [
        ["Temperature", "Capacity"],
        ["160", "1.341"],
        ["180", "1.226"],
    ]


def test_docling_retains_cell_text_when_pdf_has_no_native_words() -> None:
    pymupdf = pytest.importorskip("pymupdf")
    pdf = pymupdf.open()
    pdf.new_page()
    pdf_bytes = pdf.tobytes()
    pdf.close()
    cell = table_cell(0, 0, "Docling value", (60, 90, 155, 118))
    raw_document = {
        "tables": [
            {
                "prov": boxed_provenance(1, 60, 90, 155, 118),
                "data": {"table_cells": [cell]},
            }
        ]
    }

    warnings = _refine_table_text_from_pdf(raw_document, pdf_bytes)

    assert warnings == []
    assert cell["text"] == "Docling value"


def test_grobid_extracts_scientific_metadata_and_references() -> None:
    tei_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <TEI xmlns="http://www.tei-c.org/ns/1.0">
      <teiHeader>
        <fileDesc>
          <titleStmt>
            <title type="main">Structured Battery Paper</title>
            <author><persName><forename>Justin</forename><surname>Lee</surname></persName></author>
          </titleStmt>
        </fileDesc>
        <profileDesc><abstract><p>Battery abstract from GROBID.</p></abstract></profileDesc>
      </teiHeader>
      <text>
        <body><div><head>Experimental Methods</head><p>Cell assembly details.</p></div></body>
        <back><listBibl><biblStruct coords="2,10,20,300,30"><monogr><title>Reference One</title></monogr></biblStruct></listBibl></back>
      </text>
    </TEI>"""

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/processFulltextDocument"
        return httpx.Response(200, content=tei_xml)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        parser = GrobidParser("http://grobid:8070", 5, client=client)
        result = parser.parse(b"%PDF-test", "battery.pdf")

    assert result.document.title == "Structured Battery Paper"
    assert result.document.abstract == "Battery abstract from GROBID."
    assert result.document.authors == ("Justin Lee",)
    assert result.document.section_titles == ("Experimental Methods",)
    assert result.document.references[0].text == "Reference One"
    assert result.document.references[0].source.page_number == 2


def test_grobid_rejects_invalid_tei() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"not xml")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        parser = GrobidParser("http://grobid:8070", 5, client=client)
        with pytest.raises(ParserError, match="invalid TEI XML"):
            parser.parse(b"%PDF-test", "battery.pdf")


def test_pymupdf_parses_a_real_in_memory_pdf() -> None:
    pymupdf = pytest.importorskip("pymupdf")
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "Battery Performance Study", fontsize=20)
    page.insert_text((72, 110), "Abstract", fontsize=14)
    page.insert_text((72, 135), "This paper measures battery capacity.", fontsize=11)
    page.insert_text((72, 175), "Results", fontsize=14)
    page.insert_text((72, 200), "Capacity reached 165 mAh/g.", fontsize=11)
    pdf_bytes = pdf.tobytes()
    pdf.close()

    result = PyMuPDFParser().parse(pdf_bytes, "battery.pdf")

    assert result.document.metadata.title == "Battery Performance Study"
    assert result.document.metadata.abstract == "This paper measures battery capacity."
    assert "Results" in [section.title for section in result.document.sections]
    assert all(block.source.page_number == 1 for block in result.document.text_blocks)


def test_pymupdf_rejects_malformed_pdf() -> None:
    pytest.importorskip("pymupdf")

    with pytest.raises(ParserError, match="conversion failed"):
        PyMuPDFParser().parse(b"not a PDF", "broken.pdf")
