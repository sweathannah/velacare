"""Visit upsert shared by the kit sync API and the doctor's QR scan."""
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Visit, now
from app.schemas import VisitRecord


def upsert_visit(db: Session, record: VisitRecord, *, kit_id: str | None = None,
                 scanned_by: int | None = None) -> tuple[Visit, bool]:
    """Insert the visit if new. Returns (visit, created). Never creates duplicates, even under
    concurrent scans: the primary key on visit_id makes the database the referee."""
    visit = db.get(Visit, record.visit_id)
    created = False
    if visit is None:
        visit = Visit(**record.model_dump())
        db.add(visit)
        try:
            db.flush()
            created = True
        except IntegrityError:  # someone else inserted it a moment ago
            db.rollback()
            visit = db.get(Visit, record.visit_id)
    # provenance stamps
    if kit_id and visit.synced_at is None:
        visit.synced_at, visit.kit_id = now(), kit_id
        if not created:  # QR arrived first; the kit's copy carries the full reason text
            visit.triage_reasons = record.model_dump()["triage_reasons"]
    if scanned_by and visit.first_scanned_at is None:
        visit.first_scanned_at, visit.first_scanned_by = now(), scanned_by
    db.commit()
    return visit, created


def patient_history(db: Session, pid: str) -> list[Visit]:
    return list(db.scalars(select(Visit).where(Visit.anonymous_patient_id == pid)
                           .order_by(Visit.visit_timestamp)))
