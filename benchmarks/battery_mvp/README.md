# Battery MVP Benchmark

This benchmark implements DAPT-MVP-002 for the first DAPT MVP domain: lithium-ion battery electrode/cell performance papers.

## Files

- `papers.json` lists the 20 paper PDFs and expected support status.
- `labels/` contains structured seed labels for 15 supported papers.
- `examples/` contains the fully traceable BATT-002 Experiment IR v0.1 example.
- `schema/` contains JSON schemas for benchmark metadata, seed labels, and Experiment IR v0.1.
- `pdfs/` is the local PDF drop folder. PDFs are ignored by Git.
- `../../tools/validate_benchmark.py` validates the manifest, labels, and local PDF hashes when PDFs are present.

## PDF Naming

Use the manifest filenames exactly:

- Supported papers: `BATT-001.pdf` through `BATT-015.pdf`
- Rejected papers: `REJECT-016.pdf` through `REJECT-020.pdf`

## Label Status

- `complete_v0`: sufficient for MVP extraction/evaluation loader tests.
- `pdf_audited`: future status after page/block provenance is added.

The `complete_v0` labels remain stable extraction/evaluation seeds and use PDF text snippets as
evidence. The separate BATT-002 Experiment IR example demonstrates page-, section-, block-, table-,
and figure-level provenance without rewriting the existing 15 labels.

Regenerate or verify the Experiment IR JSON Schema from the repository root:

```bash
python3 tools/export_experiment_ir_schema.py
python3 tools/export_experiment_ir_schema.py --check
```
