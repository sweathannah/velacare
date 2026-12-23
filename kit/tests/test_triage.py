import pytest

from qr_engine.crypto import decrypt_record, encrypt_record
from qr_engine.make_qr import emergency_header, payload_from_record
from rules.triage import DEMO_VISITS, Visit, assess, to_record


def make(**overrides):
    base = dict(DEMO_VISITS["green"], facility="PHC Test")
    base.update(overrides)
    return Visit(**base)


def codes(result):
    return [r.code for r in result.reasons]


def test_green_when_all_normal():
    r = assess(make())
    assert r.level == "GREEN" and codes(r) == ["G0"]
    assert r.trend_note == "First visit - no trend data"


def test_severe_hypertension_uses_higher_reading():
    r = assess(make(bp_systolic_1=150, bp_systolic_2=162))
    assert r.level == "RED" and "R1" in codes(r)
    assert "162" in r.reasons[0].text
    assert r.warnings  # readings differ by >10


@pytest.mark.parametrize("field", ["blurred_vision", "upper_abdominal_pain"])
def test_red_symptoms(field):
    assert assess(make(**{field: True})).level == "RED"


def test_headache_with_protein_is_red_without_is_amber():
    assert "R4" in codes(assess(make(severe_headache=True, urine_protein="1+")))
    r = assess(make(severe_headache=True, urine_protein="Trace"))
    assert r.level == "AMBER" and "A3" in codes(r)


def test_never_green_with_any_symptom():
    for s in ["severe_headache", "blurred_vision", "upper_abdominal_pain", "face_hand_swelling"]:
        assert assess(make(**{s: True})).level != "GREEN"


def test_spo2_bands():
    assert assess(make(spo2_pct=88)).level == "RED"
    assert assess(make(spo2_pct=93)).level == "AMBER"


def test_rising_trend():
    prev = make(bp_systolic_1=110, bp_systolic_2=110, bp_diastolic_1=70, bp_diastolic_2=70)
    r = assess(make(bp_systolic_1=128, bp_systolic_2=126), prev)
    assert r.level == "AMBER" and r.trend_note == "Rising BP trend" and "A5" in codes(r)


def test_all_reasons_listed_highest_first():
    r = assess(make(bp_systolic_1=145, bp_diastolic_1=95, urine_protein="2+", blurred_vision=True))
    assert r.level == "RED"
    assert codes(r)[0] == "R2" and {"A1", "A2"} <= set(codes(r))


def test_out_of_range_rejected():
    with pytest.raises(ValueError, match="between 50 and 300"):
        assess(make(bp_systolic_1=400))


def test_header_exact_format():
    rec = to_record(make(bp_systolic_1=145, bp_diastolic_1=95, bp_systolic_2=140, bp_diastolic_2=90,
                         urine_protein="2+", blurred_vision=True), assess(make(blurred_vision=True)))
    rec["triage_level"] = "RED"
    assert emergency_header(rec) == "BP: 145/95 | Protein: 2+ | RED"


def test_qr_roundtrip_and_tamper():
    v = make()
    rec = payload_from_record(to_record(v, assess(v)))
    token = encrypt_record(rec)
    assert len(token) < 400  # keeps the QR small enough for a thermal printer
    out = decrypt_record(token)
    assert [r["code"] for r in out.pop("triage_reasons")] == [r["code"] for r in rec.pop("triage_reasons")]
    assert out == rec
    tampered = token[:-6] + ("A" if token[-6] != "A" else "B") + token[-5:]
    with pytest.raises(Exception):
        decrypt_record(tampered)


def test_wrong_key_rejected(monkeypatch):
    v = make()
    token = encrypt_record(payload_from_record(to_record(v, assess(v))))
    monkeypatch.setenv("MAMASHIELD_QR_KEY", "N5RGRYUo4fRUeKGb_I5OFWP19cZvJFyqAAAAAAAAAAA=")
    with pytest.raises(ValueError):
        decrypt_record(token)


def test_pii_guard():
    v = make()
    rec = to_record(v, assess(v))
    rec["patient_name"] = "Amina"
    with pytest.raises(ValueError, match="identifying"):
        payload_from_record(rec)
