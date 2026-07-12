import uuid

from fastapi import HTTPException, status
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models import Experiment, Paper
from app.schemas.experiment_ir import ExperimentIR, ExperimentRecord


class ExperimentService:
    def __init__(self, db_session: Session) -> None:
        self._db_session = db_session

    def create(self, paper_id: uuid.UUID, experiment: ExperimentIR) -> ExperimentRecord:
        if self._db_session.get(Paper, paper_id) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Paper not found.")

        record = Experiment(
            id=uuid.uuid4(),
            paper_id=paper_id,
            schema_version=experiment.schema_version,
            experiment_type=experiment.experiment_type.value,
            support_status=experiment.support_status.value,
            experiment_json=experiment.model_dump(mode="json"),
        )
        self._db_session.add(record)
        try:
            self._db_session.commit()
        except SQLAlchemyError as exc:
            self._db_session.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Experiment registry write failed.",
            ) from exc

        self._db_session.refresh(record)
        return self._to_response(record)

    def get(self, experiment_id: uuid.UUID) -> ExperimentRecord:
        record = self._db_session.get(Experiment, experiment_id)
        if record is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Experiment not found.",
            )
        return self._to_response(record)

    @staticmethod
    def _to_response(record: Experiment) -> ExperimentRecord:
        try:
            experiment = ExperimentIR.model_validate(record.experiment_json)
        except ValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Stored Experiment IR is invalid.",
            ) from exc

        return ExperimentRecord(
            experiment_id=record.id,
            paper_id=record.paper_id,
            experiment=experiment,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )
