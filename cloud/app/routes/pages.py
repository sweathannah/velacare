from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User, Visit
from app.security import current_user_optional, require_user
from app.services import patient_history
from app.templating import templates

router = APIRouter()

SYMPTOM_LABELS = {
    "severe_headache": "Severe headache",
    "blurred_vision": "Blurred vision",
    "upper_abdominal_pain": "Upper abdominal pain",
    "face_hand_swelling": "Swelling of face/hands",
}
HISTORY_LABELS = {
    "previous_pre_eclampsia": "Previous pre-eclampsia",
    "chronic_hypertension": "Chronic hypertension",
    "diabetes": "Diabetes",
}
ACTIONS = {
    "RED": "Emergency referral: assess immediately for severe pre-eclampsia.",
    "AMBER": "Urgent review: repeat BP and urine protein, consider admission for observation.",
    "GREEN": "Routine antenatal care.",
}


@router.get("/")
def home(user: User | None = Depends(current_user_optional)):
    return RedirectResponse("/scan" if user else "/login", status_code=303)


@router.get("/scan")
def scan_page(request: Request, user: User = Depends(require_user)):
    return templates.TemplateResponse(request, "scan.html", {"user": user})


@router.get("/visits/{visit_id}")
def visit_page(visit_id: str, request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)):
    visit = db.get(Visit, visit_id)
    if not visit:
        raise HTTPException(404, "Visit not found")
    history = [v for v in patient_history(db, visit.anonymous_patient_id) if v.visit_id != visit_id]
    return templates.TemplateResponse(request, "visit.html", {
        "user": user, "v": visit, "history": history, "symptoms": SYMPTOM_LABELS,
        "history_labels": HISTORY_LABELS, "action": ACTIONS[visit.triage_level],
    })


@router.get("/dashboard")
def dashboard(request: Request, level: str | None = None, user: User = Depends(require_user),
              db: Session = Depends(get_db)):
    severity = case((Visit.triage_level == "RED", 0), (Visit.triage_level == "AMBER", 1), else_=2)
    q = select(Visit).order_by(severity, Visit.visit_timestamp.desc()).limit(200)
    if level in ("RED", "AMBER", "GREEN"):
        q = q.where(Visit.triage_level == level)
    counts = dict(db.execute(select(Visit.triage_level, func.count()).group_by(Visit.triage_level)).all())
    return templates.TemplateResponse(request, "dashboard.html", {
        "user": user, "visits": list(db.scalars(q)), "counts": counts, "level": level,
    })
