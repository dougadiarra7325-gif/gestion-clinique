"""Routes Hospitalisation : admissions, sorties, occupation des lits."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import login_required_redirect, require_roles, verify_csrf_token
from app.models import Admission, Patient, User
from app.schemas import AdmissionCreate
from app.services import hospitalisation as hospi_service
from app.ui import render

router = APIRouter()


@router.get("/hospitalisation")
def hospitalisation_list(request: Request, db: Session = Depends(get_db),
                         user: User = Depends(login_required_redirect)):
    """Liste des hospitalisations (courantes d'abord)."""
    admissions = hospi_service.list_admissions(db)
    current = [a for a in admissions if a.status == "admis"]
    return render(request, db, "hospitalisation.html", {
        "user": user, "admissions": admissions, "current": current,
    })


@router.get("/hospitalisation/nouvelle")
def admission_new(request: Request, patient_id: int | None = None,
                  db: Session = Depends(get_db),
                  user: User = Depends(require_roles("admin", "infirmier", "reception"))):
    """Formulaire d'admission d'un patient."""
    patients = db.query(Patient).filter(Patient.archived.is_(False)).order_by(
        Patient.last_name).all()
    return render(request, db, "admission_form.html", {
        "user": user, "patients": patients, "patient_id": patient_id, "error": None,
    })


@router.post("/hospitalisation")
async def admission_create(request: Request, db: Session = Depends(get_db),
                           user: User = Depends(require_roles("admin", "infirmier", "reception")),
                           _: None = Depends(verify_csrf_token)):
    """Admet un patient (chambre + lit)."""
    form_data = await request.form()
    patients = db.query(Patient).filter(Patient.archived.is_(False)).order_by(
        Patient.last_name).all()
    try:
        data = AdmissionCreate(
            patient_id=int(form_data.get("patient_id")),
            room=str(form_data.get("room", "")).strip(),
            bed=str(form_data.get("bed", "")).strip(),
            reason=str(form_data.get("reason", "")).strip() or None,
            notes=str(form_data.get("notes", "")).strip() or None,
        )
        hospi_service.admit_patient(db, data, user)
    except (ValidationError, ValueError) as exc:
        msg = exc.errors()[0]["msg"] if isinstance(exc, ValidationError) else str(exc)
        return render(request, db, "admission_form.html", {
            "user": user, "patients": patients, "patient_id": None, "error": msg,
        })
    return RedirectResponse(url="/hospitalisation", status_code=303)


@router.post("/hospitalisation/{admission_id}/sortie")
def admission_discharge(request: Request, admission_id: int,
                        db: Session = Depends(get_db),
                        user: User = Depends(require_roles("admin", "medecin", "infirmier")),
                        _: None = Depends(verify_csrf_token)):
    """Sortie d'un patient hospitalisé."""
    admission = db.get(Admission, admission_id)
    if admission:
        try:
            hospi_service.discharge_patient(db, admission, user)
        except ValueError:
            pass
    return RedirectResponse(url="/hospitalisation", status_code=303)
