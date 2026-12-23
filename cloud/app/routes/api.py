import logging

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app import qr_codec
from app.config import KIT_API_KEY
from app.db import get_db
from app.models import ScanLog, User
from app.schemas import ScanRequest, SyncEnvelope, VisitRecord
from app.security import require_user_api
from app.services import upsert_visit

log = logging.getLogger("mamashield.api")
router = APIRouter(prefix="/api")


@router.post("/scan")
def scan(body: ScanRequest, user: User = Depends(require_user_api), db: Session = Depends(get_db)):
    """The browser decodes the QR (camera or uploaded image) and posts the text here.

    MamaShield QR -> decrypt, validate, store (first scan only), return the record URL.
    Any other QR  -> returned as plain text (generic QR-viewer behaviour).
    """
    text = body.qr.strip()
    if not text.startswith(qr_codec.PREFIX):
        db.add(ScanLog(user_id=user.id, outcome="not_mamashield"))
        db.commit()
        return {"kind": "plain", "text": text}
    try:
        record = VisitRecord(**qr_codec.decrypt_record(text))
    except (qr_codec.InvalidQR, ValidationError, ValueError) as exc:
        log.warning("Rejected referral QR from user %s: %s", user.id, exc)
        db.add(ScanLog(user_id=user.id, outcome="invalid"))
        db.commit()
        raise HTTPException(422, "Invalid referral QR. It may be damaged, edited, or from another system.")
    visit, created = upsert_visit(db, record, scanned_by=user.id)
    db.add(ScanLog(user_id=user.id, visit_id=visit.visit_id, outcome="ok"))
    db.commit()
    return {"kind": "referral", "visit_id": visit.visit_id, "new": created, "url": f"/visits/{visit.visit_id}"}


@router.post("/sync")
def sync(body: SyncEnvelope, x_kit_key: str = Header(...), db: Session = Depends(get_db)):
    """Kits push queued visits here when signal returns. Idempotent on visit_id."""
    if x_kit_key != KIT_API_KEY:
        raise HTTPException(401, "Unknown kit")
    results = []
    for raw in body.visits:
        vid = str(raw.get("visit_id", "?"))
        try:
            record = VisitRecord(**raw)
        except ValidationError as exc:
            reason = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
            results.append({"visit_id": vid, "status": "rejected", "reason": reason})
            continue
        _, created = upsert_visit(db, record, kit_id=body.kit_id)
        results.append({"visit_id": vid, "status": "created" if created else "already_registered"})
    return {"results": results}


@router.get("/health")
def health():
    return {"ok": True}
