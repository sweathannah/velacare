"""Server-side validation of visit records (same ranges as the kit). extra='forbid' = anonymity guard."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Reason(BaseModel):
    level: Literal["GREEN", "AMBER", "RED"]
    code: str = Field(max_length=4)
    text: str = Field(max_length=300)


class VisitRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: int = 1
    visit_id: str = Field(min_length=36, max_length=36)
    anonymous_patient_id: str = Field(min_length=1, max_length=64)
    facility: str = Field(min_length=1, max_length=160)
    visit_timestamp: str = Field(max_length=32)
    gestational_age_weeks: int = Field(ge=4, le=42)
    previous_pre_eclampsia: bool
    chronic_hypertension: bool
    diabetes: bool
    bp_systolic_1: int = Field(ge=50, le=300)
    bp_diastolic_1: int = Field(ge=30, le=200)
    bp_systolic_2: int = Field(ge=50, le=300)
    bp_diastolic_2: int = Field(ge=30, le=200)
    pulse_bpm: int = Field(ge=20, le=250)
    spo2_pct: int = Field(ge=50, le=100)
    urine_protein: Literal["Negative", "Trace", "1+", "2+", "3+"]
    severe_headache: bool
    blurred_vision: bool
    upper_abdominal_pain: bool
    face_hand_swelling: bool
    triage_level: Literal["GREEN", "AMBER", "RED"]
    triage_reasons: list[Reason] = Field(min_length=1)
    trend_note: str | None = None


class SyncEnvelope(BaseModel):
    kit_id: str = Field(max_length=64)
    submitted_at: str
    visits: list[dict] = Field(max_length=200)


class ScanRequest(BaseModel):
    qr: str = Field(max_length=4000)
