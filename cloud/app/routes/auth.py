import re

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User
from app.security import hash_password, verify_password
from app.templating import templates

router = APIRouter()
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@router.get("/signup")
def signup_page(request: Request):
    return templates.TemplateResponse(request, "signup.html", {})


@router.post("/signup")
def signup(request: Request, full_name: str = Form(...), hospital: str = Form(...), email: str = Form(...),
           password: str = Form(...), db: Session = Depends(get_db)):
    email = email.strip().lower()
    form = {"full_name": full_name, "hospital": hospital, "email": email}
    error = None
    if not EMAIL_RE.match(email):
        error = "Enter a valid email address."
    elif len(password) < 8:
        error = "Password must be at least 8 characters."
    elif db.scalar(select(User).where(User.email == email)):
        error = "An account with this email already exists. Log in instead."
    if error:
        return templates.TemplateResponse(request, "signup.html", {"error": error, "form": form}, status_code=400)
    user = User(email=email, full_name=full_name.strip(), hospital=hospital.strip(),
                password_hash=hash_password(password))
    db.add(user)
    db.commit()
    request.session["uid"] = user.id
    return RedirectResponse("/scan", status_code=303)


@router.get("/login")
def login_page(request: Request):
    return templates.TemplateResponse(request, "login.html", {})


@router.post("/login")
def login(request: Request, email: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if not user or not verify_password(password, user.password_hash):
        return templates.TemplateResponse(request, "login.html",
                                          {"error": "Wrong email or password.", "form": {"email": email}},
                                          status_code=400)
    request.session["uid"] = user.id
    return RedirectResponse("/scan", status_code=303)


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)
