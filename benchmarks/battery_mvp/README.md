# Battery MVP Benchmark

This benchmark implements DAPT-MVP-002 for the first DAPT MVP domain: lithium-ion battery electrode/cell performance papers.

## Files

- `papers.json` lists the 20 paper PDFs and expected support status.
- `labels/` contains structured seed labels for 15 supported papers.
- `schema/` contains JSON schemas for benchmark metadata and label shape.
- `pdfs/` is the local PDF drop folder. PDFs are ignored by Git.
- `../../tools/validate_benchmark.py` validates the manifest, labels, and local PDF hashes when PDFs are present.

## PDF Naming

Use the manifest filenames exactly:

- Supported papers: `BATT-001.pdf` through `BATT-015.pdf`
- Rejected papers: `REJECT-016.pdf` through `REJECT-020.pdf`

## Label Status

- `complete_v0`: sufficient for MVP extraction/evaluation loader tests.
- `pdf_audited`: future status after page/block provenance is added.

The current labels use PDF text snippets as evidence. Page-stable provenance should be added after the document parser exists.
