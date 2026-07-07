# DAPT-MVP-002 - Golden Battery Paper Benchmark Set

Status: ready for pipeline development
Date: 2026-07-07
Epic: Evaluation and Trust
Priority: P0
Estimate: 3-5 days
Depends on: DAPT-MVP-001

## Goal

Create a small, PDF-backed benchmark set for evaluating extraction and replication-readiness in the MVP battery domain.

The benchmark starts with 20 downloaded PDFs:

- 15 expected supported lithium-ion battery electrode/cell performance papers.
- 5 expected unsupported/rejected papers that test the MVP rejection boundary.
- 15 `complete_v0` seed labels based on PDF text extraction and manual normalization.

## Benchmark Location

Primary artifacts:

- `benchmarks/battery_mvp/papers.json`
- `benchmarks/battery_mvp/labels/*.json`
- `benchmarks/battery_mvp/schema/*.schema.json`
- `benchmarks/battery_mvp/pdfs/.gitkeep`
- `tools/validate_benchmark.py`

PDF files are intentionally not committed. The manifest records each expected PDF filename, file size, and SHA-256 hash so local PDF sets can be checked reproducibly.

## Inclusion Criteria

Supported benchmark papers include:

1. Battery active material, electrode, electrolyte, or cell context.
2. Experimental setup or process detail.
3. Electrochemical cycling, rate, voltage, retention, capacity, or areal-capacity result.
4. At least one quantitative target that can become a `SimulationTarget`.
5. Enough context for extraction, even when simulation needs explicit assumptions.

Unsupported benchmark papers intentionally include:

1. Review papers.
2. Computational-only studies.
3. Non-lithium-ion battery systems.
4. Non-battery electrochemical energy systems.

## Label Policy

All 15 supported-paper labels are `complete_v0` seed labels. They are complete for MVP loader and extraction-test purposes because all required fields are present, and missing paper details are represented explicitly instead of invented.

These labels should still receive a later page-level provenance pass after DAPT-MVP-005 parses PDFs into a document AST. For now, provenance is evidence-snippet based.

## Acceptance Criteria

- [x] At least 20 papers are listed with IDs, titles, expected support status, and PDF fingerprints.
- [x] At least 5 papers are explicitly expected to be rejected as unsupported.
- [x] All 15 supported papers have structured seed labels.
- [x] Benchmark metadata and labels validate with a local loader.
- [x] Benchmark references the MVP domain decision from DAPT-MVP-001.
- [x] PDF files are stored locally and excluded from Git.
- [ ] Page-level provenance is added after the parser ticket creates stable page/block IDs.

## Run Validation

From the repository root:

```bash
python3 tools/validate_benchmark.py
```

Expected result:

```text
benchmark_id=battery_mvp_v0
papers=20
supported=15
unsupported=5
complete_labels=15
pdfs_present=20
validation=ok
```
