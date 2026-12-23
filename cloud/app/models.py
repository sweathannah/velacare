from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120))
    hospital: Mapped[str] = mapped_column(String(160))
    role: Mapped[str] = mapped_column(String(20), default="doctor")  # doctor | state_officer
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Visit(Base):
    """One screening visit. visit_id (from the kit) is the dedup key for both sync and QR scan."""
    __tablename__ = "visits"
    visit_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    anonymous_patient_id: Mapped[str] = mapped_column(String(64), index=True)
    facility: Mapped[str] = mapped_column(String(160), index=True)
    visit_timestamp: Mapped[str] = mapped_column(String(32))
    gestational_age_weeks: Mapped[int] = mapped_column(Integer)
    previous_pre_eclampsia: Mapped[bool] = mapped_column(Boolean)
    chronic_hypertension: Mapped[bool] = mapped_column(Boolean)
    diabetes: Mapped[bool] = mapped_column(Boolean)
    bp_systolic_1: Mapped[int] = mapped_column(Integer)
    bp_diastolic_1: Mapped[int] = mapped_column(Integer)
    bp_systolic_2: Mapped[int] = mapped_column(Integer)
    bp_diastolic_2: Mapped[int] = mapped_column(Integer)
    pulse_bpm: Mapped[int] = mapped_column(Integer)
    spo2_pct: Mapped[int] = mapped_column(Integer)
    urine_protein: Mapped[str] = mapped_column(String(10))
    severe_headache: Mapped[bool] = mapped_column(Boolean)
    blurred_vision: Mapped[bool] = mapped_column(Boolean)
    upper_abdominal_pain: Mapped[bool] = mapped_column(Boolean)
    face_hand_swelling: Mapped[bool] = mapped_column(Boolean)
    triage_level: Mapped[str] = mapped_column(String(5), index=True)
    triage_reasons: Mapped[list] = mapped_column(JSON)
    trend_note: Mapped[str | None] = mapped_column(String(64), nullable=True)
    schema_version: Mapped[int] = mapped_column(Integer, default=1)
    # provenance
    kit_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    first_scanned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    first_scanned_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    @property
    def bp(self) -> tuple[int, int]:
        return max(self.bp_systolic_1, self.bp_systolic_2), max(self.bp_diastolic_1, self.bp_diastolic_2)


class ScanLog(Base):
    """Audit trail: every scan attempt, valid or not."""
    __tablename__ = "scan_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    visit_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    outcome: Mapped[str] = mapped_column(String(20))  # ok | invalid | not_mamashield
    scanned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
