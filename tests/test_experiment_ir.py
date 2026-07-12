import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.schemas.experiment_ir import (
    Assumption,
    Component,
    Equipment,
    ExperimentIR,
    FieldState,
    Material,
    Measurement,
    PageRange,
    Parameter,
    ProcessStep,
    Provenance,
    ReportedResult,
    SimulationTarget,
    TraceableScientificValue,
)


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_PATH = ROOT / "benchmarks" / "battery_mvp" / "examples" / "BATT-002.experiment-ir.v0.1.json"
SCHEMA_PATH = ROOT / "benchmarks" / "battery_mvp" / "schema" / "experiment-ir.v0.1.schema.json"


def load_example() -> dict:
    return json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))


def test_canonical_batt_002_example_validates_and_round_trips() -> None:
    source = load_example()

    experiment = ExperimentIR.model_validate(source)

    assert experiment.model_dump(mode="json") == source
    assert isinstance(experiment.materials[0], Material)
    assert isinstance(experiment.components[0], Component)
    assert isinstance(experiment.equipment[0], Equipment)
    assert isinstance(experiment.parameters[0], Parameter)
    assert isinstance(experiment.process_steps[0], ProcessStep)
    assert isinstance(experiment.measurements[0], Measurement)
    assert isinstance(experiment.reported_results[0], ReportedResult)
    assert isinstance(experiment.assumptions[0], Assumption)
    assert isinstance(experiment.simulation_targets[0], SimulationTarget)
    assert [step.sequence for step in experiment.process_steps] == [1, 2, 3]


@pytest.mark.parametrize(
    ("field_state", "value", "reason", "with_provenance"),
    [
        (FieldState.EXTRACTED, 25, None, True),
        (FieldState.INFERRED, 25, "Inferred from the protocol.", False),
        (FieldState.ASSUMED, 25, "Selected as an explicit default.", False),
        (FieldState.CALIBRATED, 25, "Calibrated against the curve.", False),
        (FieldState.MISSING, None, "The paper does not report this value.", False),
        (FieldState.UNSUPPORTED, None, "This field is outside the model.", False),
    ],
)
def test_all_field_states_are_supported(
    field_state: FieldState,
    value: int | None,
    reason: str | None,
    with_provenance: bool,
) -> None:
    provenance = (
        [Provenance(paper_id="BATT-002", page_range=PageRange(start=4, end=4))]
        if with_provenance
        else []
    )

    traceable = TraceableScientificValue(
        value=value,
        unit="degC",
        field_state=field_state,
        confidence=0.8,
        provenance=provenance,
        reason=reason,
    )

    assert traceable.field_state == field_state
    assert traceable.unit == "degC"


def test_extracted_value_requires_provenance() -> None:
    with pytest.raises(ValidationError, match="Extracted values require provenance"):
        TraceableScientificValue(
            value=25,
            unit="degC",
            field_state=FieldState.EXTRACTED,
            confidence=1,
        )


@pytest.mark.parametrize(
    "field_state",
    [
        FieldState.INFERRED,
        FieldState.ASSUMED,
        FieldState.CALIBRATED,
        FieldState.MISSING,
        FieldState.UNSUPPORTED,
    ],
)
def test_non_extracted_states_require_reasons(field_state: FieldState) -> None:
    value = None if field_state in {FieldState.MISSING, FieldState.UNSUPPORTED} else 25

    with pytest.raises(ValidationError, match="require a reason"):
        TraceableScientificValue(
            value=value,
            unit="degC",
            field_state=field_state,
            confidence=0.5,
        )


@pytest.mark.parametrize("field_state", [FieldState.MISSING, FieldState.UNSUPPORTED])
def test_empty_states_reject_invented_values(field_state: FieldState) -> None:
    with pytest.raises(ValidationError, match="must be null"):
        TraceableScientificValue(
            value=25,
            unit="degC",
            field_state=field_state,
            confidence=0,
            reason="No paper value exists.",
        )


@pytest.mark.parametrize("confidence", [-0.01, 1.01])
def test_confidence_must_be_between_zero_and_one(confidence: float) -> None:
    with pytest.raises(ValidationError):
        TraceableScientificValue(
            value=None,
            unit=None,
            field_state=FieldState.MISSING,
            confidence=confidence,
            reason="Not reported.",
        )


def test_provenance_preserves_source_ids_quote_and_page_range() -> None:
    provenance = Provenance(
        paper_id="BATT-002",
        section_id="section-0005",
        page_range=PageRange(start=3, end=4),
        block_id="block-00026",
        table_id="table-0001",
        figure_id="figure-0007",
        quote="NMC 622 powders were used.",
    )

    assert provenance.model_dump(mode="json") == {
        "paper_id": "BATT-002",
        "section_id": "section-0005",
        "page_range": {"start": 3, "end": 4},
        "block_id": "block-00026",
        "table_id": "table-0001",
        "figure_id": "figure-0007",
        "quote": "NMC 622 powders were used.",
    }


def test_provenance_requires_a_source_locator() -> None:
    with pytest.raises(ValidationError, match="at least one source locator"):
        Provenance(paper_id="BATT-002")


def test_page_range_rejects_reverse_order() -> None:
    with pytest.raises(ValidationError, match="must not precede"):
        PageRange(start=4, end=3)


def test_schema_rejects_unknown_version_and_extra_fields() -> None:
    wrong_version = load_example()
    wrong_version["schema_version"] = "0.2"
    with pytest.raises(ValidationError):
        ExperimentIR.model_validate(wrong_version)

    extra_field = load_example()
    extra_field["unexpected"] = True
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        ExperimentIR.model_validate(extra_field)


def test_graph_rejects_globally_duplicate_entity_ids() -> None:
    source = load_example()
    source["components"][0]["id"] = source["materials"][0]["id"]

    with pytest.raises(ValidationError, match="globally unique"):
        ExperimentIR.model_validate(source)


def test_graph_rejects_unknown_relation_endpoints() -> None:
    source = load_example()
    source["relations"][0]["source_id"] = "unknown-material"

    with pytest.raises(ValidationError, match="known entity IDs"):
        ExperimentIR.model_validate(source)


def test_graph_rejects_self_links() -> None:
    source = load_example()
    source["relations"][0]["target_id"] = source["relations"][0]["source_id"]

    with pytest.raises(ValidationError, match="cannot link an entity to itself"):
        ExperimentIR.model_validate(source)


def test_graph_rejects_duplicate_relations() -> None:
    source = load_example()
    source["relations"].append(copy.deepcopy(source["relations"][0]))

    with pytest.raises(ValidationError, match="Duplicate experiment relations"):
        ExperimentIR.model_validate(source)


def test_graph_rejects_cycles() -> None:
    source = load_example()
    source["relations"].append(
        {
            "source_id": "target-areal-capacity",
            "target_id": "material-nmc622",
            "relation": "invalid_cycle",
        }
    )

    with pytest.raises(ValidationError, match="directed acyclic graph"):
        ExperimentIR.model_validate(source)


def test_simulation_target_requires_known_reported_result() -> None:
    source = load_example()
    source["simulation_targets"][0]["reported_result_id"] = "result-unknown"

    with pytest.raises(ValidationError, match="unknown reported result"):
        ExperimentIR.model_validate(source)


def test_assumption_requires_assumed_field_state() -> None:
    source = load_example()
    source["assumptions"][0]["value"]["field_state"] = "inferred"

    with pytest.raises(ValidationError, match="must use the assumed field state"):
        ExperimentIR.model_validate(source)


def test_committed_json_schema_matches_pydantic_generation() -> None:
    result = subprocess.run(
        [sys.executable, "tools/export_experiment_ir_schema.py", "--check"],
        cwd=ROOT,
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert schema["$id"].endswith("experiment-ir/v0.1.schema.json")
