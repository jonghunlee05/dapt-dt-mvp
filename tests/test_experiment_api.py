import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.api.routes import get_experiment_service
from app.db.models import Experiment, Paper
from app.main import create_app
from app.schemas.experiment_ir import ExperimentIR
from app.services.experiments import ExperimentService


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_PATH = ROOT / "benchmarks" / "battery_mvp" / "examples" / "BATT-002.experiment-ir.v0.1.json"
NOW = datetime(2026, 7, 11, 12, 0, tzinfo=UTC)


def load_example() -> dict:
    return json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))


def make_paper() -> Paper:
    return Paper(
        id=uuid.uuid4(),
        filename="battery.pdf",
        object_path="papers/hash/battery.pdf",
        sha256=uuid.uuid4().hex * 2,
        status="PARSED",
        paper_metadata={},
    )


class FakeDbSession:
    def __init__(
        self,
        paper: Paper | None = None,
        experiments: list[Experiment] | None = None,
        fail_commit: bool = False,
    ) -> None:
        self.paper = paper
        self.experiments = {record.id: record for record in experiments or []}
        self.pending: list[Experiment] = []
        self.fail_commit = fail_commit
        self.commits = 0
        self.rollbacks = 0

    def get(self, model: type, record_id: uuid.UUID) -> Paper | Experiment | None:
        if model is Paper and self.paper is not None and self.paper.id == record_id:
            return self.paper
        if model is Experiment:
            return self.experiments.get(record_id)
        return None

    def add(self, record: Experiment) -> None:
        self.pending.append(record)

    def commit(self) -> None:
        self.commits += 1
        if self.fail_commit:
            raise SQLAlchemyError("database unavailable")
        for record in self.pending:
            self.experiments[record.id] = record
        self.pending.clear()

    def rollback(self) -> None:
        self.rollbacks += 1
        self.pending.clear()

    def refresh(self, record: Experiment) -> None:
        record.created_at = NOW
        record.updated_at = NOW


def make_stored_experiment(
    paper: Paper,
    experiment_json: dict | None = None,
) -> Experiment:
    experiment = Experiment(
        id=uuid.uuid4(),
        paper_id=paper.id,
        schema_version="0.1",
        experiment_type="battery_cell_performance",
        support_status="supported",
        experiment_json=experiment_json or load_example(),
    )
    experiment.created_at = NOW
    experiment.updated_at = NOW
    return experiment


def make_client(service: ExperimentService) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_experiment_service] = lambda: service
    return TestClient(app)


def test_create_experiment_endpoint_persists_revision_and_returns_201() -> None:
    paper = make_paper()
    db_session = FakeDbSession(paper=paper)
    client = make_client(ExperimentService(db_session))
    source = load_example()

    response = client.post(f"/papers/{paper.id}/experiments", json=source)

    assert response.status_code == 201
    body = response.json()
    assert uuid.UUID(body["experiment_id"])
    assert body["paper_id"] == str(paper.id)
    assert body["experiment"] == source
    assert body["created_at"] == NOW.isoformat().replace("+00:00", "Z")
    assert db_session.commits == 1
    stored = db_session.experiments[uuid.UUID(body["experiment_id"])]
    assert stored.schema_version == "0.1"
    assert stored.experiment_type == "battery_cell_performance"
    assert stored.support_status == "supported"
    assert stored.experiment_json == source


def test_get_experiment_endpoint_returns_exact_persisted_ir() -> None:
    paper = make_paper()
    stored = make_stored_experiment(paper)
    client = make_client(ExperimentService(FakeDbSession(paper, [stored])))

    response = client.get(f"/experiments/{stored.id}")

    assert response.status_code == 200
    assert response.json()["experiment_id"] == str(stored.id)
    assert response.json()["experiment"] == load_example()


def test_multiple_posts_create_distinct_revisions_for_one_paper() -> None:
    paper = make_paper()
    db_session = FakeDbSession(paper=paper)
    service = ExperimentService(db_session)
    experiment = ExperimentIR.model_validate(load_example())

    first = service.create(paper.id, experiment)
    second = service.create(paper.id, experiment)

    assert first.experiment_id != second.experiment_id
    assert len(db_session.experiments) == 2
    assert all(record.paper_id == paper.id for record in db_session.experiments.values())


def test_create_experiment_returns_404_for_unknown_paper() -> None:
    client = make_client(ExperimentService(FakeDbSession()))

    response = client.post(f"/papers/{uuid.uuid4()}/experiments", json=load_example())

    assert response.status_code == 404
    assert response.json()["error"]["message"] == "Paper not found."


def test_get_experiment_returns_404_for_unknown_record() -> None:
    client = make_client(ExperimentService(FakeDbSession()))

    response = client.get(f"/experiments/{uuid.uuid4()}")

    assert response.status_code == 404
    assert response.json()["error"]["message"] == "Experiment not found."


def test_create_experiment_returns_422_for_invalid_ir() -> None:
    paper = make_paper()
    client = make_client(ExperimentService(FakeDbSession(paper=paper)))
    source = load_example()
    source["schema_version"] = "0.2"

    response = client.post(f"/papers/{paper.id}/experiments", json=source)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_create_experiment_returns_serializable_422_for_model_validator_error() -> None:
    paper = make_paper()
    client = make_client(ExperimentService(FakeDbSession(paper=paper)))
    source = load_example()
    source["assumptions"][0]["value"]["field_state"] = "calibrated"

    response = client.post(f"/papers/{paper.id}/experiments", json=source)

    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "validation_error"
    assert body["details"][0]["loc"] == ["body", "assumptions", 0]
    assert "must use the assumed field state" in body["details"][0]["msg"]


def test_database_failure_rolls_back_and_returns_500() -> None:
    paper = make_paper()
    db_session = FakeDbSession(paper=paper, fail_commit=True)
    service = ExperimentService(db_session)

    with pytest.raises(HTTPException) as exc_info:
        service.create(paper.id, ExperimentIR.model_validate(load_example()))

    assert exc_info.value.status_code == 500
    assert exc_info.value.detail == "Experiment registry write failed."
    assert db_session.rollbacks == 1
    assert not db_session.pending


def test_invalid_stored_ir_returns_structured_500() -> None:
    paper = make_paper()
    stored = make_stored_experiment(paper, {"schema_version": "0.2"})
    service = ExperimentService(FakeDbSession(paper, [stored]))

    with pytest.raises(HTTPException) as exc_info:
        service.get(stored.id)

    assert exc_info.value.status_code == 500
    assert exc_info.value.detail == "Stored Experiment IR is invalid."
