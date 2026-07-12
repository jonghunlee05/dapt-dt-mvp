# DAPT-MVP-007 - Define Experiment Intermediate Representation Schema

Status: ready for review
Date: 2026-07-11
Epic: Experiment Modeling
Priority: P0
Estimate: 5-8 days
Depends on: DAPT-MVP-001

## Goal

Define version `0.1` of the structured experiment model used by extraction, simulation, trust,
and interactive-environment workflows. The model represents battery experiment facts and their
directed relationships without inventing values that the paper does not provide.

## Schema

Primary artifacts:

- `app/schemas/experiment_ir.py`
- `benchmarks/battery_mvp/schema/experiment-ir.v0.1.schema.json`
- `benchmarks/battery_mvp/examples/BATT-002.experiment-ir.v0.1.json`

The IR models materials, components, equipment, process steps, parameters, measurements, reported
results, assumptions, simulation targets, provenance, and directed relations. Scientific values
carry units, confidence, provenance, a field state, and an optional explanation.

Supported field states are `extracted`, `inferred`, `assumed`, `calibrated`, `missing`, and
`unsupported`. Extracted values require provenance. Inferred, assumed, calibrated, missing, and
unsupported values require explanations. Missing and unsupported values must remain null.

Entity IDs are globally unique. Relations must reference existing IDs, cannot point to themselves,
cannot be duplicated, and must form a directed acyclic graph. Simulation targets must reference a
reported result in the same IR.

## Persistence API

- `POST /papers/{paper_id}/experiments`
- `GET /experiments/{experiment_id}`

POST creates an immutable experiment revision and returns `201`. Multiple revisions may belong to
the same paper. GET retrieves one revision by ID and revalidates its JSONB payload against schema
version `0.1`.

The existing `experiments` table stores the complete IR in `experiment_json` and mirrors schema
version, experiment type, and support status in indexed columns. No model or migration change is
required.

## JSON Schema

`tools/export_experiment_ir_schema.py` generates deterministic JSON Schema draft 2020-12 output.
Its `--check` mode fails when the committed artifact is stale. The BATT-002 canonical example uses
stable Document AST provenance while the existing 15 `complete_v0` seed labels remain unchanged.

## Acceptance Criteria

- [x] A manually authored battery experiment validates against the Pydantic schema.
- [x] Scientific values retain units, provenance, confidence, and field state.
- [x] Missing and assumed values are explicit and cannot silently become paper facts.
- [x] Experiment relations form a validated directed graph.
- [x] Experiment revisions can be persisted and retrieved through the API.
- [x] JSON Schema can be generated and checked deterministically.

## Validation

The complete automated suite passes 102 tests. Coverage includes all six field states, confidence
and provenance constraints, explicit missing values, assumption rules, schema-version rejection,
unknown fields, global ID uniqueness, relation references, self-links, duplicate edges, cycles,
simulation-target references, JSON round-tripping, revision persistence, rollback, API errors, and
OpenAPI registration.

Repository-wide Ruff lint, ticket-scoped formatting, Docker Compose validation, a fresh API image
build, deterministic JSON Schema checking, and the 20-paper benchmark validator all pass. The
existing benchmark remains at 15 supported labels, 5 unsupported papers, and 15 complete seed
labels.

Live PostgreSQL validation created BATT-002 experiment revision
`81214a79-a81d-4fa6-9895-03601eafda02` with `201`, retrieved it with `200`, and confirmed an exact
v0.1 JSON round-trip containing 12 directed relations.
