"""Local SQLite store for the PHC laptop / kit. Works with no internet.

Every visit is saved here first (persist-before-print), then queued for cloud sync.
Visits are never deleted by sync.
"""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path(os.environ.get("MAMASHIELD_DB", Path(__file__).resolve().parents[1] / "data" / "visits.db"))

COLUMNS = [
    "visit_id", "anonymous_patient_id", "facility", "visit_timestamp", "gestational_age_weeks",
    "previous_pre_eclampsia", "chronic_hypertension", "diabetes",
    "bp_systolic_1", "bp_diastolic_1", "bp_systolic_2", "bp_diastolic_2",
    "pulse_bpm", "spo2_pct", "urine_protein",
    "severe_headache", "blurred_vision", "upper_abdominal_pain", "face_hand_swelling",
    "triage_level", "triage_reasons", "trend_note", "schema_version",
]
BOOL_COLS = {"previous_pre_eclampsia", "chronic_hypertension", "diabetes", "severe_headache",
             "blurred_vision", "upper_abdominal_pain", "face_hand_swelling"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS visits (
    visit_id TEXT PRIMARY KEY,
    anonymous_patient_id TEXT NOT NULL,
    facility TEXT NOT NULL,
    visit_timestamp TEXT NOT NULL,
    gestational_age_weeks INTEGER NOT NULL,
    previous_pre_eclampsia INTEGER NOT NULL,
    chronic_hypertension INTEGER NOT NULL,
    diabetes INTEGER NOT NULL,
    bp_systolic_1 INTEGER NOT NULL, bp_diastolic_1 INTEGER NOT NULL,
    bp_systolic_2 INTEGER NOT NULL, bp_diastolic_2 INTEGER NOT NULL,
    pulse_bpm INTEGER NOT NULL,
    spo2_pct INTEGER NOT NULL,
    urine_protein TEXT NOT NULL,
    severe_headache INTEGER NOT NULL, blurred_vision INTEGER NOT NULL,
    upper_abdominal_pain INTEGER NOT NULL, face_hand_swelling INTEGER NOT NULL,
    triage_level TEXT NOT NULL,
    triage_reasons TEXT NOT NULL,
    trend_note TEXT,
    schema_version INTEGER NOT NULL DEFAULT 1,
    sync_status TEXT NOT NULL DEFAULT 'queued',   -- queued | synced | rejected
    sync_error TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_visits_patient ON visits(anonymous_patient_id, visit_timestamp);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
"""


@contextmanager
def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init() -> None:
    with connect() as c:
        c.executescript(SCHEMA)


def _row_to_record(row: sqlite3.Row) -> dict:
    rec = dict(row)
    rec["triage_reasons"] = json.loads(rec["triage_reasons"])
    for k in BOOL_COLS:
        rec[k] = bool(rec[k])
    return rec


def save_visit(record: dict) -> None:
    values = [json.dumps(record[c]) if c == "triage_reasons" else record[c] for c in COLUMNS]
    with connect() as c:
        c.execute(f"INSERT INTO visits ({','.join(COLUMNS)}) VALUES ({','.join('?' * len(COLUMNS))})", values)


def get(visit_id: str) -> dict | None:
    with connect() as c:
        row = c.execute("SELECT * FROM visits WHERE visit_id=?", (visit_id,)).fetchone()
    return _row_to_record(row) if row else None


def latest() -> dict | None:
    with connect() as c:
        row = c.execute("SELECT * FROM visits ORDER BY visit_timestamp DESC, created_at DESC LIMIT 1").fetchone()
    return _row_to_record(row) if row else None


def latest_for_patient(pid: str) -> dict | None:
    with connect() as c:
        row = c.execute("SELECT * FROM visits WHERE anonymous_patient_id=? "
                        "ORDER BY visit_timestamp DESC LIMIT 1", (pid,)).fetchone()
    return _row_to_record(row) if row else None


def history(pid: str) -> list[dict]:
    with connect() as c:
        rows = c.execute("SELECT * FROM visits WHERE anonymous_patient_id=? ORDER BY visit_timestamp",
                         (pid,)).fetchall()
    return [_row_to_record(r) for r in rows]


def queued() -> list[dict]:
    """Unsynced visits, oldest first (spec 5.5 rule 2)."""
    with connect() as c:
        rows = c.execute("SELECT * FROM visits WHERE sync_status='queued' ORDER BY visit_timestamp").fetchall()
    return [_row_to_record(r) for r in rows]


def mark(visit_id: str, status: str, error: str | None = None) -> None:
    with connect() as c:
        c.execute("UPDATE visits SET sync_status=?, sync_error=? WHERE visit_id=?", (status, error, visit_id))


def counts() -> dict[str, int]:
    with connect() as c:
        rows = c.execute("SELECT sync_status, COUNT(*) FROM visits GROUP BY sync_status").fetchall()
    return {r[0]: r[1] for r in rows}


def get_setting(key: str) -> str | None:
    with connect() as c:
        row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row[0] if row else None


def set_setting(key: str, value: str) -> None:
    with connect() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES (?, ?)", (key, value))
