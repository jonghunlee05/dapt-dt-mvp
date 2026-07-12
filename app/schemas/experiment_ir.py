import uuid
from datetime import datetime
from enum import Enum
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator


EXPERIMENT_IR_SCHEMA_VERSION = "0.1"

EntityId = Annotated[
    str,
    Field(min_length=1, max_length=128, pattern=r"^[A-Za-z][A-Za-z0-9_.-]*$"),
]
ScientificValue = str | int | float | bool | list[float] | list[str]
ValueT = TypeVar("ValueT")


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FieldState(str, Enum):
    EXTRACTED = "extracted"
    INFERRED = "inferred"
    ASSUMED = "assumed"
    CALIBRATED = "calibrated"
    MISSING = "missing"
    UNSUPPORTED = "unsupported"


class ExperimentType(str, Enum):
    BATTERY_CELL_PERFORMANCE = "battery_cell_performance"


class ExperimentSupportStatus(str, Enum):
    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"


class PageRange(StrictModel):
    start: int = Field(ge=1)
    end: int = Field(ge=1)

    @model_validator(mode="after")
    def validate_order(self) -> "PageRange":
        if self.end < self.start:
            raise ValueError("Page range end must not precede its start.")
        return self


class Provenance(StrictModel):
    paper_id: str = Field(min_length=1, max_length=128)
    section_id: str | None = Field(default=None, min_length=1, max_length=128)
    page_range: PageRange | None = None
    block_id: str | None = Field(default=None, min_length=1, max_length=128)
    table_id: str | None = Field(default=None, min_length=1, max_length=128)
    figure_id: str | None = Field(default=None, min_length=1, max_length=128)
    quote: str | None = Field(default=None, min_length=1, max_length=4000)

    @model_validator(mode="after")
    def validate_source_locator(self) -> "Provenance":
        if not any(
            (
                self.section_id,
                self.page_range,
                self.block_id,
                self.table_id,
                self.figure_id,
                self.quote,
            )
        ):
            raise ValueError("Provenance requires at least one source locator.")
        return self


class TraceableValue(StrictModel, Generic[ValueT]):
    value: ValueT | None
    unit: str | None = Field(default=None, min_length=1, max_length=64)
    field_state: FieldState
    confidence: float = Field(ge=0, le=1)
    provenance: list[Provenance] = Field(default_factory=list)
    reason: str | None = Field(default=None, min_length=1, max_length=1000)

    @model_validator(mode="after")
    def validate_field_state_contract(self) -> "TraceableValue[ValueT]":
        if self.field_state == FieldState.EXTRACTED and not self.provenance:
            raise ValueError("Extracted values require provenance.")

        reason_required_states = {
            FieldState.INFERRED,
            FieldState.ASSUMED,
            FieldState.CALIBRATED,
            FieldState.MISSING,
            FieldState.UNSUPPORTED,
        }
        if self.field_state in reason_required_states and not self.reason:
            raise ValueError(f"{self.field_state.value} values require a reason.")

        empty_value_states = {FieldState.MISSING, FieldState.UNSUPPORTED}
        if self.field_state in empty_value_states and self.value is not None:
            raise ValueError(f"{self.field_state.value} values must be null.")
        return self


TraceableText = TraceableValue[str]
TraceableScientificValue = TraceableValue[ScientificValue]


class Parameter(StrictModel):
    id: EntityId
    name: TraceableText
    value: TraceableScientificValue
    description: TraceableText | None = None


class Material(StrictModel):
    id: EntityId
    name: TraceableText
    role: TraceableText
    parameters: list[Parameter]


class Component(StrictModel):
    id: EntityId
    name: TraceableText
    component_type: TraceableText
    state: TraceableText | None = None
    parameters: list[Parameter]


class Equipment(StrictModel):
    id: EntityId
    name: TraceableText
    equipment_type: TraceableText
    parameters: list[Parameter]


class ProcessStep(StrictModel):
    id: EntityId
    name: TraceableText
    sequence: int = Field(ge=0)
    description: TraceableText | None = None
    parameters: list[Parameter]


class Measurement(StrictModel):
    id: EntityId
    name: TraceableText
    method: TraceableText
    parameters: list[Parameter]


class ReportedResult(StrictModel):
    id: EntityId
    metric: TraceableText
    value: TraceableScientificValue
    context: TraceableText | None = None


class Assumption(StrictModel):
    id: EntityId
    field_path: str = Field(min_length=1, max_length=512)
    value: TraceableScientificValue

    @model_validator(mode="after")
    def validate_assumed_state(self) -> "Assumption":
        if self.value.field_state != FieldState.ASSUMED:
            raise ValueError("Assumption values must use the assumed field state.")
        return self


class SimulationTarget(StrictModel):
    id: EntityId
    reported_result_id: EntityId
    metric: TraceableText
    value: TraceableScientificValue
    context: TraceableText | None = None


class ExperimentRelation(StrictModel):
    source_id: EntityId
    target_id: EntityId
    relation: str = Field(min_length=1, max_length=128)


class ExperimentIR(StrictModel):
    schema_version: Literal["0.1"]
    experiment_type: ExperimentType
    support_status: ExperimentSupportStatus
    materials: list[Material]
    components: list[Component]
    equipment: list[Equipment]
    parameters: list[Parameter]
    process_steps: list[ProcessStep]
    measurements: list[Measurement]
    reported_results: list[ReportedResult]
    assumptions: list[Assumption]
    simulation_targets: list[SimulationTarget]
    relations: list[ExperimentRelation]

    @model_validator(mode="after")
    def validate_graph(self) -> "ExperimentIR":
        entity_ids = self._collect_entity_ids()
        if len(entity_ids) != len(set(entity_ids)):
            raise ValueError("Experiment entity IDs must be globally unique.")

        known_ids = set(entity_ids)
        result_ids = {result.id for result in self.reported_results}
        for target in self.simulation_targets:
            if target.reported_result_id not in result_ids:
                raise ValueError(
                    f"Simulation target {target.id} references an unknown reported result."
                )

        edges: set[tuple[str, str, str]] = set()
        adjacency: dict[str, set[str]] = {entity_id: set() for entity_id in entity_ids}
        for relation in self.relations:
            if relation.source_id not in known_ids or relation.target_id not in known_ids:
                raise ValueError("Experiment relations must reference known entity IDs.")
            if relation.source_id == relation.target_id:
                raise ValueError("Experiment relations cannot link an entity to itself.")

            edge = (relation.source_id, relation.target_id, relation.relation)
            if edge in edges:
                raise ValueError("Duplicate experiment relations are not allowed.")
            edges.add(edge)
            adjacency[relation.source_id].add(relation.target_id)

        if _has_cycle(adjacency):
            raise ValueError("Experiment relations must form a directed acyclic graph.")
        return self

    def _collect_entity_ids(self) -> list[str]:
        entities = [
            *self.materials,
            *self.components,
            *self.equipment,
            *self.parameters,
            *self.process_steps,
            *self.measurements,
            *self.reported_results,
            *self.assumptions,
            *self.simulation_targets,
        ]
        entity_ids = [entity.id for entity in entities]
        for entity in [
            *self.materials,
            *self.components,
            *self.equipment,
            *self.process_steps,
            *self.measurements,
        ]:
            entity_ids.extend(parameter.id for parameter in entity.parameters)
        return entity_ids


class ExperimentRecord(StrictModel):
    experiment_id: uuid.UUID
    paper_id: uuid.UUID
    experiment: ExperimentIR
    created_at: datetime
    updated_at: datetime


def _has_cycle(adjacency: dict[str, set[str]]) -> bool:
    states = {node_id: 0 for node_id in adjacency}

    def visit(node_id: str) -> bool:
        if states[node_id] == 1:
            return True
        if states[node_id] == 2:
            return False

        states[node_id] = 1
        for target_id in adjacency[node_id]:
            if visit(target_id):
                return True
        states[node_id] = 2
        return False

    return any(visit(node_id) for node_id in adjacency if states[node_id] == 0)
