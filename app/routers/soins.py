"""Routes Soins infirmiers : liste, création, marquage fait / à faire."""
from datetime import date

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import login_required_redirect, require_roles, verify_csrf_token
from app.models import NursingCare, Patient, User
from app.schemas import NursingCareCreate
from app.services import soins as soins_service
from app.ui import render

router = APIRouter()


@router.get("/soins")
def cares_list(request: Request, db: Session = Depends(get_db),
               user: User = Depends(login_required_redirect)):
    """Soins infirmiers : à faire d'abord, puis les faits."""
    cares = soins_service.list_cares(db)
    return render(request, db, "soins.html", {"user": user, "cares": cares})


@router.get("/soins/nouveau")
def care_new(request: Request, patient_id: int | None = None,
             db: Session = Depends(get_db),
             user: User = Depends(require_roles("admin", "infirmier", "medecin"))):
    """Formulaire de création d'un soin infirmier."""
    patients = db.query(Patient).filter(Patient.archived.is_(False)).order_by(
        Patient.last_name).all()
    return render(request, db, "soin_form.html", {
        "user": user, "patients": patients, "patient_id": patient_id,
        "today": date.today(), "error": None,
    })


@router.post("/soins")
async def care_create(request: Request, db: Session = Depends(get_db),
                      user: User = Depends(require_roles("admin", "infirmier", "medecin")),
                      _: None = Depends(verify_csrf_token)):
    """Crée un soin infirmier à suivre."""
    form_data = await request.form()
    patients = db.query(Patient).filter(Patient.archived.is_(False)).order_by(
        Patient.last_name).all()
    try:
        data = NursingCareCreate(
            patient_id=int(form_data.get("patient_id")),
            care_type=str(form_data.get("care_type", "pansement")),
            scheduled_date=date.fromisoformat(str(form_data.get("scheduled_date"))),
            nurse=str(form_data.get("nurse", "")).strip() or None,
            notes=str(form_data.get("notes", "")).strip() or None,
        )
        soins_service.create_care(db, data, user)
    except (ValidationError, ValueError, TypeError) as exc:
        msg = exc.errors()[0]["msg"] if isinstance(exc, ValidationError) else str(exc)
        return render(request, db, "soin_form.html", {
            "user": user, "patients": patients, "patient_id": None,
            "today": date.today(), "error": msg,
        })
    return RedirectResponse(url="/soins", status_code=303)


@router.post("/soins/{care_id}/fait")
def care_done(request: Request, care_id: int, db: Session = Depends(get_db),
              user: User = Depends(require_roles("admin", "infirmier", "medecin")),
              _: None = Depends(verify_csrf_token)):
    """Marque un soin comme fait."""
    care = db.get(NursingCare, care_id)
    if care and not care.archived:
        try:
            soins_service.mark_done(db, care, user)
        except ValueError:
            pass
    return RedirectResponse(url="/soins", status_code=303)


@router.post("/soins/{care_id}/a-faire")
def care_reopen(request: Request, care_id: int, db: Session = Depends(get_db),
                user: User = Depends(require_roles("admin", "infirmier", "medecin")),
                _: None = Depends(verify_csrf_token)):
    """Remet un soin en « à faire »."""
    care = db.get(NursingCare, care_id)
    if care and not care.archived:
        soins_service.mark_pending(db, care, user)
    return RedirectResponse(url="/soins", status_code=303)
