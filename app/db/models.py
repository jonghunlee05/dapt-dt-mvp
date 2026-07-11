import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class Paper(Base, TimestampMixin):
    __tablename__ = "papers"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    filename: Mapped[str] = mapped_column(String(512), nullable=False)
    object_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    paper_metadata: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    document_asts: Mapped[list["DocumentAST"]] = relationship(back_populates="paper")
    experiments: Mapped[list["Experiment"]] = relationship(back_populates="paper")


class DocumentAST(Base, TimestampMixin):
    __tablename__ = "document_ast"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    paper_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("papers.id", ondelete="CASCADE"), index=True)
    parser_name: Mapped[str] = mapped_column(String(128), nullable=False)
    parser_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    ast_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    parser_metadata: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    error_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    paper: Mapped[Paper] = relationship(back_populates="document_asts")


class Experiment(Base, TimestampMixin):
    __tablename__ = "experiments"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    paper_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("papers.id", ondelete="CASCADE"), index=True)
    schema_version: Mapped[str] = mapped_column(String(64), nullable=False)
    experiment_type: Mapped[str] = mapped_column(String(128), nullable=False)
    support_status: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    experiment_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    paper: Mapped[Paper] = relationship(back_populates="experiments")
    simulation_runs: Mapped[list["SimulationRun"]] = relationship(back_populates="experiment")
    virtual_environments: Mapped[list["VirtualEnvironment"]] = relationship(back_populates="experiment")
    scenarios: Mapped[list["Scenario"]] = relationship(back_populates="experiment")


class SimulationRun(Base, TimestampMixin):
    __tablename__ = "simulation_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    experiment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("experiments.id", ondelete="CASCADE"),
        index=True,
    )
    status: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    adapter_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    input_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    output_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    error_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    experiment: Mapped[Experiment] = relationship(back_populates="simulation_runs")


class VirtualEnvironment(Base, TimestampMixin):
    __tablename__ = "virtual_environments"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    experiment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("experiments.id", ondelete="CASCADE"),
        index=True,
    )
    schema_version: Mapped[str] = mapped_column(String(64), nullable=False)
    scene_graph: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    experiment: Mapped[Experiment] = relationship(back_populates="virtual_environments")
    scenarios: Mapped[list["Scenario"]] = relationship(back_populates="virtual_environment")


class Scenario(Base, TimestampMixin):
    __tablename__ = "scenarios"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    experiment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("experiments.id", ondelete="CASCADE"),
        index=True,
    )
    virtual_environment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("virtual_environments.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    parameter_overrides: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    experiment: Mapped[Experiment] = relationship(back_populates="scenarios")
    virtual_environment: Mapped[VirtualEnvironment | None] = relationship(back_populates="scenarios")
