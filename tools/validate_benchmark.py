#!/usr/bin/env python3
"""Validate the DAPT battery MVP benchmark with stdlib-only checks."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BENCHMARK_DIR = ROOT / "benchmarks" / "battery_mvp"
PAPERS_PATH = BENCHMARK_DIR / "papers.json"
PDF_DIR = BENCHMARK_DIR / "pdfs"


def fail(message: str) -> None:
    raise SystemExit(f"validation=failed reason={message}")


def load_json(path: Path) -> dict:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError:
        fail(f"missing file: {path.relative_to(ROOT)}")
    except json.JSONDecodeError as exc:
        fail(f"invalid json in {path.relative_to(ROOT)}: {exc}")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    benchmark = load_json(PAPERS_PATH)
    papers = benchmark.get("papers")
    if not isinstance(papers, list):
        fail("papers must be a list")

    ids = [paper.get("id") for paper in papers]
    if len(ids) != len(set(ids)):
        fail("paper ids must be unique")

    supported = [paper for paper in papers if paper.get("expected_support_status") == "supported"]
    unsupported = [paper for paper in papers if paper.get("expected_support_status") == "unsupported"]
    if len(papers) != benchmark["expected_counts"]["papers"]:
        fail("paper count does not match expected_counts")
    if len(supported) != benchmark["expected_counts"]["supported"]:
        fail("supported count does not match expected_counts")
    if len(unsupported) != benchmark["expected_counts"]["unsupported"]:
        fail("unsupported count does not match expected_counts")

    complete_labels = 0
    pdfs_present = 0
    for paper in papers:
        for required in (
            "id",
            "title",
            "pdf_filename",
            "pdf_size_bytes",
            "pdf_sha256",
            "expected_support_status",
            "expected_result_types",
            "label_file",
            "rationale",
        ):
            if required not in paper:
                fail(f"{paper.get('id', '<unknown>')} missing {required}")

        pdf_path = PDF_DIR / paper["pdf_filename"]
        if pdf_path.exists():
            pdfs_present += 1
            if pdf_path.stat().st_size != paper["pdf_size_bytes"]:
                fail(f"{paper['id']} PDF size mismatch")
            if sha256(pdf_path) != paper["pdf_sha256"]:
                fail(f"{paper['id']} PDF sha256 mismatch")

        label_file = paper.get("label_file")
        if not label_file:
            continue

        label = load_json(BENCHMARK_DIR / label_file)
        if label.get("paper_id") != paper["id"]:
            fail(f"{label_file} paper_id does not match manifest id")
        if label.get("support_status") != paper["expected_support_status"]:
            fail(f"{label_file} support_status does not match manifest")
        if label.get("label_status") == "complete_v0":
            complete_labels += 1
        if label.get("support_status") == "supported" and not label.get("reported_results"):
            fail(f"{label_file} supported label requires reported_results")

    if complete_labels != benchmark["expected_counts"]["complete_v0_labels"]:
        fail("complete_v0 label count does not match expected_counts")

    print(f"benchmark_id={benchmark.get('benchmark_id')}")
    print(f"papers={len(papers)}")
    print(f"supported={len(supported)}")
    print(f"unsupported={len(unsupported)}")
    print(f"complete_labels={complete_labels}")
    print(f"pdfs_present={pdfs_present}")
    print("validation=ok")


if __name__ == "__main__":
    main()
