import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.qr_codec import encrypt_record


def record(**over):
    r = dict(
        schema_version=1, visit_id=str(uuid.uuid4()), anonymous_patient_id="P-0001", facility="PHC Test",
        visit_timestamp="2026-12-20T10:00:00", gestational_age_weeks=34, previous_pre_eclampsia=False,
        chronic_hypertension=False, diabetes=False, bp_systolic_1=145, bp_diastolic_1=95, bp_systolic_2=142,
        bp_diastolic_2=93, pulse_bpm=96, spo2_pct=97, urine_protein="2+", severe_headache=False,
        blurred_vision=True, upper_abdominal_pain=False, face_hand_swelling=False, triage_level="RED",
        triage_reasons=[{"level": "RED", "code": "R2", "text": "RED: Blurred vision reported"}],
        trend_note="First visit - no trend data",
    )
    r.update(over)
    return r


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def doctor(client):
    r = client.post("/signup", data={"full_name": "Dr Test", "hospital": "GH", "email": "doc@test.ng",
                                     "password": "secret123"}, follow_redirects=False)
    assert r.status_code == 303
    return client


def test_pages_require_login():
    with TestClient(app) as anon:
        assert anon.get("/scan", follow_redirects=False).headers["location"] == "/login"
        assert anon.post("/api/scan", json={"qr": "x"}).status_code == 401


def test_signup_validation(client):
    r = client.post("/signup", data={"full_name": "x", "hospital": "y", "email": "bad", "password": "secret123"})
    assert r.status_code == 400 and "valid email" in r.text
    r = client.post("/signup", data={"full_name": "x", "hospital": "y", "email": "a@b.ng", "password": "short"})
    assert r.status_code == 400


def test_login_wrong_password(doctor):
    assert doctor.post("/login", data={"email": "doc@test.ng", "password": "nope-nope"}).status_code == 400


def test_scan_creates_once_and_displays(doctor):
    rec = record()
    qr = encrypt_record(rec)
    r1 = doctor.post("/api/scan", json={"qr": qr}).json()
    assert r1["kind"] == "referral" and r1["new"] is True
    r2 = doctor.post("/api/scan", json={"qr": qr}).json()
    assert r2["new"] is False and r2["visit_id"] == rec["visit_id"]
    page = doctor.get(r1["url"])
    assert page.status_code == 200 and "BP: 145/95 | Protein: 2+ | RED" in page.text


def test_tampered_qr_rejected(doctor):
    qr = encrypt_record(record())
    bad = qr[:-4] + ("AAAA" if not qr.endswith("AAAA") else "BBBB")
    assert doctor.post("/api/scan", json={"qr": bad}).status_code == 422


def test_plain_qr_shown_as_text(doctor):
    r = doctor.post("/api/scan", json={"qr": "https://example.com"}).json()
    assert r == {"kind": "plain", "text": "https://example.com"}


def test_sync_idempotent_and_merges_with_scan(client, doctor):
    rec = record()
    doctor.post("/api/scan", json={"qr": encrypt_record(rec)})
    bad = record(spo2_pct=20)
    env = {"kit_id": "kit-1", "submitted_at": "2026-12-20T12:00:00", "visits": [rec, bad]}
    res = client.post("/api/sync", json=env, headers={"X-Kit-Key": "test-kit-key"}).json()["results"]
    assert res[0]["status"] == "already_registered"
    assert res[1]["status"] == "rejected" and "spo2_pct" in res[1]["reason"]
    assert client.post("/api/sync", json=env, headers={"X-Kit-Key": "wrong"}).status_code == 401


def test_sync_rejects_extra_identifying_fields(client):
    env = {"kit_id": "kit-1", "submitted_at": "x", "visits": [record(patient_name="Amina")]}
    res = client.post("/api/sync", json=env, headers={"X-Kit-Key": "test-kit-key"}).json()["results"]
    assert res[0]["status"] == "rejected"


def test_dashboard_lists(doctor):
    assert "Referrals" in doctor.get("/dashboard").text
