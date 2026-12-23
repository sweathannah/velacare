"""MamaShield offline triage: vitals + symptoms -> GREEN / AMBER / RED with exact reasons.

Runs fully offline on the PHC laptop (later: on the kit itself).
Rules follow docs/specs/spec.md section 5.1. All thresholds are PROPOSED DEFAULTS
and must be signed off by a qualified clinician before field use.

Usage (from the kit/ folder):
    python rules/triage.py                 # interactive visit entry
    python rules/triage.py --demo red      # non-interactive demo visit (red|amber|green)
    python rules/triage.py --history P-0001
"""
from __future__ import annotations

import argparse
import sys
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # allow `python rules/triage.py`

from rules import storage  # noqa: E402

PROTEIN_GRADES = ["Negative", "Trace", "1+", "2+", "3+"]
SYMPTOMS = {
    "severe_headache": "Severe headache",
    "blurred_vision": "Blurred vision",
    "upper_abdominal_pain": "Upper abdominal pain",
    "face_hand_swelling": "Swelling of face/hands",
}
HISTORY = {
    "previous_pre_eclampsia": "Previous pre-eclampsia",
    "chronic_hypertension": "Chronic hypertension",
    "diabetes": "Diabetes",
}
RANGES = {  # field: (min, max, unit)
    "gestational_age_weeks": (4, 42, "weeks"),
    "bp_systolic": (50, 300, "mmHg"),
    "bp_diastolic": (30, 200, "mmHg"),
    "pulse_bpm": (20, 250, "bpm"),
    "spo2_pct": (50, 100, "%"),
}

# Proposed thresholds (pending clinical validation)
SEVERE_SYS, SEVERE_DIA = 160, 110
HTN_SYS, HTN_DIA = 140, 90
SPO2_RED, SPO2_GREEN = 90, 95
TREND_SYS, TREND_DIA = 15, 10
BP_PAIR_MAX_DIFF = 10

LEVEL_RANK = {"GREEN": 0, "AMBER": 1, "RED": 2}


@dataclass
class Visit:
    anonymous_patient_id: str
    facility: str
    gestational_age_weeks: int
    previous_pre_eclampsia: bool
    chronic_hypertension: bool
    diabetes: bool
    bp_systolic_1: int
    bp_diastolic_1: int
    bp_systolic_2: int
    bp_diastolic_2: int
    pulse_bpm: int
    spo2_pct: int
    urine_protein: str
    severe_headache: bool
    blurred_vision: bool
    upper_abdominal_pain: bool
    face_hand_swelling: bool
    visit_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    visit_timestamp: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    @property
    def bp(self) -> tuple[int, int]:
        """Conservative BP: the higher systolic and higher diastolic of the two readings."""
        return max(self.bp_systolic_1, self.bp_systolic_2), max(self.bp_diastolic_1, self.bp_diastolic_2)

    @property
    def protein_rank(self) -> int:
        return PROTEIN_GRADES.index(self.urine_protein)


@dataclass
class Reason:
    level: str
    code: str
    text: str


@dataclass
class TriageResult:
    level: str
    reasons: list[Reason]
    trend_note: str | None = None
    warnings: list[str] = field(default_factory=list)


def validate(visit: Visit) -> None:
    """Raise ValueError if any field is outside the allowed range (spec 5.1.1 rule 2)."""
    checks = {
        "gestational_age_weeks": [visit.gestational_age_weeks],
        "bp_systolic": [visit.bp_systolic_1, visit.bp_systolic_2],
        "bp_diastolic": [visit.bp_diastolic_1, visit.bp_diastolic_2],
        "pulse_bpm": [visit.pulse_bpm],
        "spo2_pct": [visit.spo2_pct],
    }
    for name, values in checks.items():
        lo, hi, unit = RANGES[name]
        for v in values:
            if not lo <= v <= hi:
                raise ValueError(f"{name} must be between {lo} and {hi} {unit} (got {v})")
    if visit.urine_protein not in PROTEIN_GRADES:
        raise ValueError(f"urine_protein must be one of {PROTEIN_GRADES}")
    if not visit.anonymous_patient_id.strip() or not visit.facility.strip():
        raise ValueError("anonymous_patient_id and facility are required")


def assess(visit: Visit, previous: Visit | dict | None = None) -> TriageResult:
    """Apply RED and AMBER rules. Highest level wins; every fired rule is listed."""
    validate(visit)
    sys_, dia = visit.bp
    bp_txt = f"BP {sys_}/{dia}"
    reasons: list[Reason] = []
    warnings: list[str] = []

    def fire(level: str, code: str, text: str) -> None:
        reasons.append(Reason(level, code, f"{level}: {text}"))

    if (abs(visit.bp_systolic_1 - visit.bp_systolic_2) > BP_PAIR_MAX_DIFF
            or abs(visit.bp_diastolic_1 - visit.bp_diastolic_2) > BP_PAIR_MAX_DIFF):
        warnings.append("Readings differ by more than 10 mmHg. Consider re-measuring. Triage used the higher reading.")

    # RED rules: emergency referral
    if sys_ >= SEVERE_SYS or dia >= SEVERE_DIA:
        fire("RED", "R1", f"Severe hypertension: {bp_txt} (threshold >={SEVERE_SYS}/{SEVERE_DIA})")
    if visit.blurred_vision:
        fire("RED", "R2", "Blurred vision reported")
    if visit.upper_abdominal_pain:
        fire("RED", "R3", "Upper abdominal pain reported")
    if visit.severe_headache and visit.protein_rank >= 2:
        fire("RED", "R4", f"Severe headache with urine protein {visit.urine_protein}")
    if visit.spo2_pct < SPO2_RED:
        fire("RED", "R5", f"Low oxygen: SpO2 {visit.spo2_pct}% (threshold <{SPO2_RED}%)")
    if visit.urine_protein == "3+":
        fire("RED", "R6", "Heavy proteinuria: urine protein 3+")

    # AMBER rules: urgent review
    if not (sys_ >= SEVERE_SYS or dia >= SEVERE_DIA) and (sys_ >= HTN_SYS or dia >= HTN_DIA):
        fire("AMBER", "A1", f"Raised blood pressure: {bp_txt} (threshold >={HTN_SYS}/{HTN_DIA})")
    if visit.urine_protein in ("1+", "2+"):
        fire("AMBER", "A2", f"Proteinuria: urine protein {visit.urine_protein}")
    if visit.severe_headache and visit.protein_rank < 2:
        fire("AMBER", "A3", f"Severe headache (urine protein {visit.urine_protein})")
    if visit.face_hand_swelling:
        fire("AMBER", "A4", "Swelling of face/hands reported")

    trend_note = None
    if previous is None:
        trend_note = "First visit - no trend data"
    else:
        prev = previous if isinstance(previous, dict) else asdict(previous)
        p_sys = max(prev["bp_systolic_1"], prev["bp_systolic_2"])
        p_dia = max(prev["bp_diastolic_1"], prev["bp_diastolic_2"])
        if sys_ - p_sys >= TREND_SYS or dia - p_dia >= TREND_DIA:
            trend_note = "Rising BP trend"
            fire("AMBER", "A5", f"Rising BP trend: {p_sys}/{p_dia} -> {sys_}/{dia} since last visit")

    if SPO2_RED <= visit.spo2_pct < SPO2_GREEN:
        fire("AMBER", "A6", f"Borderline oxygen: SpO2 {visit.spo2_pct}% (routine >={SPO2_GREEN}%)")
    if visit.previous_pre_eclampsia:
        fire("AMBER", "A7", "History of previous pre-eclampsia")

    if not reasons:
        return TriageResult("GREEN", [Reason("GREEN", "G0", "GREEN: All parameters within routine range")],
                            trend_note, warnings)

    reasons.sort(key=lambda r: -LEVEL_RANK[r.level])
    level = reasons[0].level
    # Safety net (spec rule 12): never GREEN with any warning symptom.
    assert not (level == "GREEN" and any(getattr(visit, s) for s in SYMPTOMS))
    return TriageResult(level, reasons, trend_note, warnings)


ACTIONS = {
    "RED": "EMERGENCY: refer to hospital NOW. Give the printed slip to the patient/escort.",
    "AMBER": "URGENT REVIEW: recheck within 24-48 h or discuss with the referral doctor.",
    "GREEN": "ROUTINE: continue normal antenatal care schedule.",
}


def to_record(visit: Visit, result: TriageResult) -> dict:
    """The canonical visit record (spec 6.1). Saved locally, packed into the QR, synced to cloud."""
    rec = asdict(visit)
    rec.update(
        schema_version=1,
        triage_level=result.level,
        triage_reasons=[asdict(r) for r in result.reasons],
        trend_note=result.trend_note,
    )
    return rec


# ---------------------------------------------------------------- terminal UI
COLORS = {"RED": "\033[41;97m", "AMBER": "\033[43;30m", "GREEN": "\033[42;30m"}
RESET = "\033[0m"


def ask_int(prompt: str, rng: str) -> int:
    lo, hi, unit = RANGES[rng]
    while True:
        raw = input(f"{prompt} ({lo}-{hi} {unit}): ").strip()
        if raw.isdigit() and lo <= int(raw) <= hi:
            return int(raw)
        print(f"  Invalid value: must be between {lo} and {hi} {unit}.")


def ask_bool(prompt: str) -> bool:
    while True:
        raw = input(f"{prompt} [y/n]: ").strip().lower()
        if raw in ("y", "yes", "n", "no"):
            return raw.startswith("y")
        print("  Please answer y or n.")


def ask_text(prompt: str, default: str | None = None) -> str:
    while True:
        raw = input(f"{prompt}{f' [{default}]' if default else ''}: ").strip() or (default or "")
        if raw:
            return raw
        print("  This field is required.")


def ask_protein() -> str:
    opts = " / ".join(PROTEIN_GRADES)
    while True:
        raw = input(f"Urine protein ({opts}): ").strip()
        match = [g for g in PROTEIN_GRADES if g.lower() == raw.lower()]
        if match:
            return match[0]
        print(f"  Must be one of: {opts}")


def enter_visit() -> Visit:
    print("\n=== MamaShield: new screening visit (no names, use the anonymous ID) ===")
    pid = ask_text("Anonymous patient ID (e.g. P-0001)")
    facility = ask_text("Facility", default=storage.get_setting("facility"))
    storage.set_setting("facility", facility)
    ga = ask_int("Gestational age", "gestational_age_weeks")
    print("-- History --")
    hist = {k: ask_bool(label) for k, label in HISTORY.items()}
    print("-- Warning symptoms --")
    sx = {k: ask_bool(label) for k, label in SYMPTOMS.items()}
    print("-- Vitals --")
    s1 = ask_int("BP reading 1 systolic", "bp_systolic")
    d1 = ask_int("BP reading 1 diastolic", "bp_diastolic")
    s2 = ask_int("BP reading 2 systolic", "bp_systolic")
    d2 = ask_int("BP reading 2 diastolic", "bp_diastolic")
    pulse = ask_int("Pulse", "pulse_bpm")
    spo2 = ask_int("SpO2", "spo2_pct")
    protein = ask_protein()
    return Visit(pid, facility, ga, **hist, bp_systolic_1=s1, bp_diastolic_1=d1, bp_systolic_2=s2,
                 bp_diastolic_2=d2, pulse_bpm=pulse, spo2_pct=spo2, urine_protein=protein, **sx)


DEMO_VISITS = {
    "red": dict(anonymous_patient_id="P-DEMO-RED", gestational_age_weeks=34, previous_pre_eclampsia=False,
                chronic_hypertension=False, diabetes=False, bp_systolic_1=145, bp_diastolic_1=95,
                bp_systolic_2=142, bp_diastolic_2=93, pulse_bpm=96, spo2_pct=97, urine_protein="2+",
                severe_headache=False, blurred_vision=True, upper_abdominal_pain=False, face_hand_swelling=True),
    "amber": dict(anonymous_patient_id="P-DEMO-AMBER", gestational_age_weeks=30, previous_pre_eclampsia=False,
                  chronic_hypertension=False, diabetes=False, bp_systolic_1=146, bp_diastolic_1=92,
                  bp_systolic_2=144, bp_diastolic_2=90, pulse_bpm=88, spo2_pct=98, urine_protein="Trace",
                  severe_headache=False, blurred_vision=False, upper_abdominal_pain=False, face_hand_swelling=False),
    "green": dict(anonymous_patient_id="P-DEMO-GREEN", gestational_age_weeks=26, previous_pre_eclampsia=False,
                  chronic_hypertension=False, diabetes=False, bp_systolic_1=118, bp_diastolic_1=76,
                  bp_systolic_2=116, bp_diastolic_2=74, pulse_bpm=82, spo2_pct=99, urine_protein="Negative",
                  severe_headache=False, blurred_vision=False, upper_abdominal_pain=False, face_hand_swelling=False),
}


def print_result(visit: Visit, result: TriageResult) -> None:
    s, d = visit.bp
    print(f"\n{COLORS[result.level]}  {result.level}  {RESET}  BP {s}/{d} | Protein {visit.urine_protein} "
          f"| SpO2 {visit.spo2_pct}% | Pulse {visit.pulse_bpm}")
    for r in result.reasons:
        print(f"  [{r.code}] {r.text}")
    if result.trend_note:
        print(f"  Note: {result.trend_note}")
    for w in result.warnings:
        print(f"  WARNING: {w}")
    print(f"  -> {ACTIONS[result.level]}\n")


def print_history(pid: str) -> None:
    rows = storage.history(pid)
    if not rows:
        print("No previous visits")
        return
    print(f"History for {pid}:")
    for r in rows:
        s, d = max(r["bp_systolic_1"], r["bp_systolic_2"]), max(r["bp_diastolic_1"], r["bp_diastolic_2"])
        print(f"  {r['visit_timestamp']}  GA {r['gestational_age_weeks']}w  BP {s}/{d}  "
              f"protein {r['urine_protein']:<8} {r['triage_level']:<5}  [{r['sync_status']}]")


def main() -> None:
    ap = argparse.ArgumentParser(description="MamaShield offline triage")
    ap.add_argument("--demo", choices=DEMO_VISITS, help="run a pre-filled demo visit")
    ap.add_argument("--history", metavar="PATIENT_ID", help="show visit history for a patient")
    ap.add_argument("--no-slip", action="store_true", help="do not generate the referral QR slip")
    args = ap.parse_args()

    storage.init()
    if args.history:
        print_history(args.history)
        return

    if args.demo:
        visit = Visit(facility=storage.get_setting("facility") or "PHC Demo, Kaduna", **DEMO_VISITS[args.demo])
    else:
        visit = enter_visit()

    prev = storage.latest_for_patient(visit.anonymous_patient_id)
    result = assess(visit, prev)
    record = to_record(visit, result)

    try:  # spec rule 10: persist before print
        storage.save_visit(record)
    except Exception as exc:  # noqa: BLE001
        print(f"Could not save the visit, so no slip was printed ({exc}). Free up space and retry.")
        sys.exit(1)

    print_result(visit, result)
    print_history(visit.anonymous_patient_id)

    if not args.no_slip:
        from qr_engine.make_qr import make_slip
        try:
            path = make_slip(record)
            print(f"\nReferral slip saved: {path}")
        except Exception as exc:  # noqa: BLE001
            print(f"\nSlip generation failed ({exc}). The visit is saved; retry with: python qr_engine/make_qr.py")


if __name__ == "__main__":
    main()
