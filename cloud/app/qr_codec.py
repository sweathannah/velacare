"""Referral QR codec: compact encoding + AES-256-GCM. Contract: docs/qr_format.md.

QR text = "MS1." + base64url( nonce[12] || AES-GCM(key, json(compact_list), aad=b"MS1") )

The compact list keeps the QR small (about version 10), so it prints cleanly on a cheap
thermal printer and scans with any phone. AES-GCM is authenticated: an edited QR fails to decrypt.

THIS FILE IS DUPLICATED from kit/qr_engine/crypto.py. Keep the two identical.
"""
from __future__ import annotations

import base64
import json
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PREFIX = "MS1."
AAD = b"MS1"
# DEV ONLY: shared key so the demo works with no setup. In production set MAMASHIELD_QR_KEY
# (generate with: python qr_engine/make_qr.py --gen-key) to the same value on kit and cloud.
DEV_KEY = "DP4urPQLcGjVcdpqq2Qqy2ux0HUQ1t9nEb1QycfiBEA="

PROTEIN = ["Negative", "Trace", "1+", "2+", "3+"]
HISTORY_BITS = ["previous_pre_eclampsia", "chronic_hypertension", "diabetes"]
SYMPTOM_BITS = ["severe_headache", "blurred_vision", "upper_abdominal_pain", "face_hand_swelling"]
TREND = [None, "First visit - no trend data", "Rising BP trend"]
LEVEL = {"G": "GREEN", "A": "AMBER", "R": "RED"}


class InvalidQR(ValueError):
    """Raised when a QR is not ours, was tampered with, or fails validation."""


def _key() -> bytes:
    key = base64.urlsafe_b64decode(os.environ.get("MAMASHIELD_QR_KEY") or DEV_KEY)
    if len(key) != 32:
        raise ValueError("MAMASHIELD_QR_KEY must be 32 bytes, base64url-encoded")
    return key


def _bits(rec: dict, names: list[str]) -> int:
    return sum(1 << i for i, n in enumerate(names) if rec[n])


def pack(rec: dict) -> list:
    return [
        rec["schema_version"], rec["visit_id"].replace("-", ""), rec["anonymous_patient_id"], rec["facility"],
        rec["visit_timestamp"], rec["gestational_age_weeks"], _bits(rec, HISTORY_BITS),
        rec["bp_systolic_1"], rec["bp_diastolic_1"], rec["bp_systolic_2"], rec["bp_diastolic_2"],
        rec["pulse_bpm"], rec["spo2_pct"], PROTEIN.index(rec["urine_protein"]), _bits(rec, SYMPTOM_BITS),
        rec["triage_level"][0], ",".join(r["code"] for r in rec["triage_reasons"]), TREND.index(rec["trend_note"]),
    ]


def reason_text(code: str, rec: dict) -> str:
    s = max(rec["bp_systolic_1"], rec["bp_systolic_2"])
    d = max(rec["bp_diastolic_1"], rec["bp_diastolic_2"])
    p, o = rec["urine_protein"], rec["spo2_pct"]
    return {
        "R1": f"RED: Severe hypertension: BP {s}/{d} (threshold >=160/110)",
        "R2": "RED: Blurred vision reported",
        "R3": "RED: Upper abdominal pain reported",
        "R4": f"RED: Severe headache with urine protein {p}",
        "R5": f"RED: Low oxygen: SpO2 {o}% (threshold <90%)",
        "R6": "RED: Heavy proteinuria: urine protein 3+",
        "A1": f"AMBER: Raised blood pressure: BP {s}/{d} (threshold >=140/90)",
        "A2": f"AMBER: Proteinuria: urine protein {p}",
        "A3": f"AMBER: Severe headache (urine protein {p})",
        "A4": "AMBER: Swelling of face/hands reported",
        "A5": "AMBER: Rising BP trend since last visit",
        "A6": f"AMBER: Borderline oxygen: SpO2 {o}% (routine >=95%)",
        "A7": "AMBER: History of previous pre-eclampsia",
        "G0": "GREEN: All parameters within routine range",
    }.get(code, f"Unknown rule {code}")


def unpack(v: list) -> dict:
    if not isinstance(v, list) or len(v) != 18 or v[0] != 1:
        raise InvalidQR("Unsupported payload version/shape")
    h = v[1]
    rec = {
        "schema_version": v[0], "visit_id": f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:]}",
        "anonymous_patient_id": v[2], "facility": v[3], "visit_timestamp": v[4], "gestational_age_weeks": v[5],
        "bp_systolic_1": v[7], "bp_diastolic_1": v[8], "bp_systolic_2": v[9], "bp_diastolic_2": v[10],
        "pulse_bpm": v[11], "spo2_pct": v[12], "urine_protein": PROTEIN[v[13]],
        "triage_level": LEVEL[v[15]], "trend_note": TREND[v[17]],
    }
    rec.update({n: bool(v[6] >> i & 1) for i, n in enumerate(HISTORY_BITS)})
    rec.update({n: bool(v[14] >> i & 1) for i, n in enumerate(SYMPTOM_BITS)})
    rec["triage_reasons"] = [{"level": c and LEVEL[c[0]], "code": c, "text": reason_text(c, rec)}
                             for c in v[16].split(",") if c]
    return rec


def encrypt_record(rec: dict) -> str:
    nonce = os.urandom(12)
    raw = json.dumps(pack(rec), separators=(",", ":"), ensure_ascii=False).encode()
    blob = nonce + AESGCM(_key()).encrypt(nonce, raw, AAD)
    return PREFIX + base64.urlsafe_b64encode(blob).decode().rstrip("=")


def decrypt_record(qr_text: str) -> dict:
    qr_text = qr_text.strip()
    if not qr_text.startswith(PREFIX):
        raise InvalidQR("Not a MamaShield referral QR")
    try:
        b64 = qr_text[len(PREFIX):]
        blob = base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4))
        raw = AESGCM(_key()).decrypt(blob[:12], blob[12:], AAD)
        return unpack(json.loads(raw))
    except InvalidQR:
        raise
    except Exception as exc:  # wrong key, tampered bytes, bad JSON: all rejected the same way
        raise InvalidQR("Invalid referral QR") from exc
