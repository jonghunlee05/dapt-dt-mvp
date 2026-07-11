from dataclasses import dataclass
from typing import Any

import httpx
from lxml import etree

from app.parsers.base import ParserError, ParserOutput
from app.schemas.document_ast import BoundingBox, Reference, SourceLocation


TEI_NAMESPACE = {"tei": "http://www.tei-c.org/ns/1.0"}


@dataclass(frozen=True)
class GrobidDocument:
    title: str | None
    abstract: str | None
    authors: tuple[str, ...]
    section_titles: tuple[str, ...]
    references: tuple[Reference, ...]


class GrobidParser:
    name = "grobid"

    def __init__(
        self,
        base_url: str,
        timeout_seconds: float,
        client: httpx.Client | None = None,
        parser_version: str = "0.9.0",
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._client = client
        self._parser_version = parser_version

    def parse(self, pdf_bytes: bytes, filename: str) -> ParserOutput[GrobidDocument]:
        client = self._client or httpx.Client(timeout=self._timeout_seconds)
        owns_client = self._client is None
        try:
            response = client.post(
                f"{self._base_url}/api/processFulltextDocument",
                files=[
                    ("input", (filename, pdf_bytes, "application/pdf")),
                    ("includeRawCitations", (None, "1")),
                    ("teiCoordinates", (None, "figure")),
                    ("teiCoordinates", (None, "biblStruct")),
                    ("teiCoordinates", (None, "formula")),
                ],
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise ParserError(f"GROBID request failed: {exc}") from exc
        finally:
            if owns_client:
                client.close()

        return ParserOutput(
            parser_name=self.name,
            parser_version=self._parser_version,
            document=self._parse_tei(response.content),
        )

    @staticmethod
    def _parse_tei(tei_xml: bytes) -> GrobidDocument:
        parser = etree.XMLParser(resolve_entities=False, no_network=True, recover=False)
        try:
            root = etree.fromstring(tei_xml, parser=parser)
        except etree.XMLSyntaxError as exc:
            raise ParserError(f"GROBID returned invalid TEI XML: {exc}") from exc

        title = _first_text(
            root,
            [
                "//tei:teiHeader//tei:titleStmt/tei:title[@type='main'][1]",
                "//tei:teiHeader//tei:titleStmt/tei:title[1]",
            ],
        )
        abstract = _first_text(root, ["//tei:teiHeader//tei:profileDesc/tei:abstract[1]"])

        authors: list[str] = []
        for author in root.xpath("//tei:teiHeader//tei:author", namespaces=TEI_NAMESPACE):
            name = _clean_text(" ".join(author.xpath(".//tei:persName//text()", namespaces=TEI_NAMESPACE)))
            if name and name not in authors:
                authors.append(name)

        section_titles: list[str] = []
        for heading in root.xpath("//tei:text/tei:body//tei:div/tei:head", namespaces=TEI_NAMESPACE):
            heading_text = _element_text(heading)
            if heading_text:
                section_titles.append(heading_text)

        references: list[Reference] = []
        reference_nodes = root.xpath(
            "//tei:text/tei:back//tei:listBibl/tei:biblStruct",
            namespaces=TEI_NAMESPACE,
        )
        for index, reference_node in enumerate(reference_nodes):
            reference_text = _element_text(reference_node)
            if not reference_text:
                continue
            references.append(
                Reference(
                    id=f"grobid-reference-{index + 1:04d}",
                    text=reference_text,
                    source=_coordinates(reference_node),
                )
            )

        return GrobidDocument(
            title=title,
            abstract=abstract,
            authors=tuple(authors),
            section_titles=tuple(section_titles),
            references=tuple(references),
        )


def _first_text(root: Any, paths: list[str]) -> str | None:
    for path in paths:
        matches = root.xpath(path, namespaces=TEI_NAMESPACE)
        if matches:
            value = _element_text(matches[0])
            if value:
                return value
    return None


def _element_text(element: Any) -> str:
    return _clean_text(" ".join(element.itertext()))


def _clean_text(value: str) -> str:
    return " ".join(value.split())


def _coordinates(element: Any) -> SourceLocation | None:
    coordinates = element.get("coords")
    if not coordinates:
        return None
    first_box = coordinates.split(";", 1)[0].split(",")
    if len(first_box) != 5:
        return None
    try:
        page_number = int(first_box[0])
        left, top, width, height = (float(value) for value in first_box[1:])
    except (TypeError, ValueError):
        return None
    return SourceLocation(
        page_number=page_number,
        bounding_box=BoundingBox(
            left=left,
            top=top,
            right=left + width,
            bottom=top + height,
            coordinate_origin="TOPLEFT",
        ),
    )
