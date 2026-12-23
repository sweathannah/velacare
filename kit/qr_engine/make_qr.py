"""Build the printable referral slip: encrypted QR + anonymous emergency header.

Usage (from the kit/ folder):
    python qr_engine/make_qr.py                 # slip for the most recent saved visit
    python qr_engine/make_qr.py --visit <id>    # slip for a specific visit
    python qr_engine/make_qr.py --decode-text "MS1...."  # debug: decrypt a scanned QR string
    python qr_engine/make_qr.py --gen-key       # print a new production key
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import qrcode  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from qr_engine.crypto import decrypt_record, encrypt_record  # noqa: E402

OUTPUT_DIR = Path(__file__).resolve().parents[1] / "output"
MAX_QR_CHARS = 600  # guard: beyond this, cheap printers/cameras struggle (spec 5.2.3 #3)

# Whitelist = the anonymity guard. Any key not listed here (e.g. "name", "phone") aborts the slip.
ALLOWED_FIELDS = {
    "schema_version", "visit_id", "anonymous_patient_id", "facility", "visit_timestamp",
    "gestational_age_weeks", "previous_pre_eclampsia", "chronic_hypertension", "diabetes",
    "bp_systolic_1", "bp_diastolic_1", "bp_systolic_2", "bp_diastolic_2", "pulse_bpm", "spo2_pct",
    "urine_protein", "severe_headache", "blurred_vision", "upper_abdominal_pain", "face_hand_swelling",
    "triage_level", "triage_reasons", "trend_note",
}


def payload_from_record(record: dict) -> dict:
    extra = set(record) - ALLOWED_FIELDS - {"sync_status", "sync_error", "created_at"}
    if extra:
        raise ValueError(f"Refusing to build slip: non-whitelisted (possibly identifying) fields {sorted(extra)}")
    missing = ALLOWED_FIELDS - set(record)
    if missing:
        raise ValueError(f"Visit record incomplete, missing {sorted(missing)}")
    return {k: record[k] for k in ALLOWED_FIELDS}


def emergency_header(record: dict) -> str:
    """Exact format from spec 5.2.1 rule 4, e.g. 'BP: 145/95 | Protein: 2+ | RED'."""
    s = max(record["bp_systolic_1"], record["bp_systolic_2"])
    d = max(record["bp_diastolic_1"], record["bp_diastolic_2"])
    return f"BP: {s}/{d} | Protein: {record['urine_protein']} | {record['triage_level']}"


def _font(size: int):
    for name in ("arialbd.ttf", "DejaVuSans-Bold.ttf", "Arial Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


LEVEL_RGB = {"RED": (200, 30, 30), "AMBER": (230, 150, 0), "GREEN": (20, 140, 60)}


def make_slip(record: dict, out_dir: Path = OUTPUT_DIR) -> Path:
    payload = payload_from_record(record)
    qr_text = encrypt_record(payload)
    if len(qr_text) > MAX_QR_CHARS:
        raise ValueError(f"Referral payload too large for a QR ({len(qr_text)} chars)")

    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=8, border=4)
    qr.add_data(qr_text)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="black", back_color="white").convert("RGB")

    header = emergency_header(record)
    meta = [record["facility"], record["visit_timestamp"].replace("T", " "), f"Visit {record['visit_id'][:8]}"]
    w = max(qr_img.width, 520)
    h = 70 + qr_img.height + 30 * len(meta) + 30
    slip = Image.new("RGB", (w, h), "white")
    draw = ImageDraw.Draw(slip)
    draw.rectangle([0, 0, w, 60], fill=LEVEL_RGB[record["triage_level"]])
    draw.text((w // 2, 30), header, fill="white", font=_font(26), anchor="mm")
    slip.paste(qr_img, ((w - qr_img.width) // 2, 66))
    y = 66 + qr_img.height + 4
    for line in meta:
        draw.text((w // 2, y + 12), line, fill="black", font=_font(18), anchor="mm")
        y += 30
    draw.text((w // 2, y + 10), "MamaShield referral. Scan at the hospital.", fill=(90, 90, 90),
              font=_font(14), anchor="mm")

    out_dir.mkdir(parents=True, exist_ok=True)
    per_visit = out_dir / f"referral_{record['visit_id'][:8]}.png"
    slip.save(per_visit)
    latest = out_dir / "referral_qr.png"
    shutil.copyfile(per_visit, latest)
    print(header)
    return latest


def main() -> None:
    ap = argparse.ArgumentParser(description="MamaShield referral slip generator")
    ap.add_argument("--visit", help="visit_id (default: most recent visit)")
    ap.add_argument("--gen-key", action="store_true", help="print a new AES-256 key for MAMASHIELD_QR_KEY")
    ap.add_argument("--decode-text", metavar="QR_TEXT", help="decrypt a scanned QR string (debug)")
    args = ap.parse_args()

    if args.gen_key:
        import base64
        import os
        print(base64.urlsafe_b64encode(os.urandom(32)).decode())
        return
    if args.decode_text:
        import json
        print(json.dumps(decrypt_record(args.decode_text), indent=2))
        return

    from rules import storage
    storage.init()
    record = storage.get(args.visit) if args.visit else storage.latest()
    if not record:
        sys.exit("No saved visit found. Run: python rules/triage.py")
    print(f"Slip saved: {make_slip(record)}")


if __name__ == "__main__":
    main()
