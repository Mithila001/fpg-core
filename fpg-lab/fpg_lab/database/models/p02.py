from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from fpg_lab.database.base import Base
from fpg_lab.database.models.common import utc_now
from fpg_lab.database.types import JSONDocument


class P02Run(Base):
    __tablename__ = "fpg_p02_run"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    outcome: Mapped[str | None] = mapped_column(String(32))
    stop_reason: Mapped[str | None] = mapped_column(String(64))
    request: Mapped[dict] = mapped_column(JSONDocument, nullable=False)
    settings: Mapped[dict] = mapped_column(JSONDocument, nullable=False)
    system_configuration_id: Mapped[int] = mapped_column(
        ForeignKey("fpg_comm_system_configuration.id", ondelete="RESTRICT")
    )
    system_configuration_snapshot: Mapped[dict] = mapped_column(JSONDocument, nullable=False)
    system_configuration_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    fpg_core_version: Mapped[str] = mapped_column(String(64), nullable=False)
    preprocessing: Mapped[dict | None] = mapped_column(JSONDocument)
    effective_profiles: Mapped[dict | None] = mapped_column(JSONDocument)
    current_stage: Mapped[str | None] = mapped_column(String(64))
    candidate_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    best_candidate_score: Mapped[float | None] = mapped_column(Float)
    best_floor_plan_score: Mapped[float | None] = mapped_column(Float)
    best_attempt_id: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[dict | None] = mapped_column(JSONDocument)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    queue_seconds: Mapped[float | None] = mapped_column(Float)
    compute_seconds: Mapped[float | None] = mapped_column(Float)
    shutdown_seconds: Mapped[float | None] = mapped_column(Float)


class P02Candidate(Base):
    __tablename__ = "fpg_p02_candidate"
    __table_args__ = (UniqueConstraint("run_id", "number"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(
        ForeignKey("fpg_p02_run.id", ondelete="CASCADE"), index=True
    )
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    score: Mapped[float | None] = mapped_column(Float)
    acceptance_reason: Mapped[str | None] = mapped_column(String(32))
    data: Mapped[dict] = mapped_column(JSONDocument, nullable=False)


class P02Attempt(Base):
    __tablename__ = "fpg_p02_attempt"
    __table_args__ = (UniqueConstraint("candidate_id", "number"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    candidate_id: Mapped[int] = mapped_column(
        ForeignKey("fpg_p02_candidate.id", ondelete="CASCADE"), index=True
    )
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    score: Mapped[float | None] = mapped_column(Float)
    passed_critical: Mapped[bool | None] = mapped_column()
    data: Mapped[dict] = mapped_column(JSONDocument, nullable=False)
