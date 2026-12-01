"""Routes Laboratoire : demandes d'analyses, statuts, résultats."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import login_required_redirect, require_roles, verify_csrf_token
from app.models import Consultation, LabRequest, Patient, User
from app.schemas import LabRequestCreate
from app.services import laboratoire as labo_service
from app.ui import render

router = APIRouter()


@router.get("/laboratoire")
def labo_list(request: Request, statut: str | None = None,
              db: Session = Depends(get_db),
              user: User = Depends(login_required_redirect)):
    """Liste des demandes d'analyses (filtrées par statut si demandé)."""
    requests = labo_service.list_requests(db, statut if statut in ("demandee", "en_cours", "terminee") else None)
    return render(request, db, "laboratoire.html", {
        "user": user, "requests": requests, "statut": statut,
    })


@router.get("/laboratoire/nouvelle")
def labo_new(request: Request, patient_id: int | None = None,
             consultation_id: int | None = None,
             db: Session = Depends(get_db),
             user: User = Depends(require_roles("admin", "medecin", "infirmier"))):
    """Formulaire de demande d'analyse."""
    patients = db.query(Patient).filter(Patient.archived.is_(False)).order_by(
        Patient.last_name).all()
    return render(request, db, "labo_form.html", {
        "user": user, "patients": patients, "patient_id": patient_id,
        "consultation_id": consultation_id, "error": None,
    })


@router.post("/laboratoire")
async def labo_create(request: Request, db: Session = Depends(get_db),
                      user: User = Depends(require_roles("admin", "medecin", "infirmier")),
                      _: None = Depends(verify_csrf_token)):
    """Crée une demande d'analyse."""
    form_data = await request.form()
    patients = db.query(Patient).filter(Patient.archived.is_(False)).order_by(
        Patient.last_name).all()
    try:
        data = LabRequestCreate(
            patient_id=int(form_data.get("patient_id")),
            consultation_id=int(form_data.get("consultation_id"))
            if str(form_data.get("consultation_id", "")).strip() else None,
            test_name=str(form_data.get("test_name", "")).strip(),
        )
        labo_service.create_request(db, data, user)
    except (ValidationError, ValueError) as exc:
        msg = exc.errors()[0]["msg"] if isinstance(exc, ValidationError) else str(exc)
        return render(request, db, "labo_form.html", {
            "user": user, "patients": patients, "patient_id": None,
            "consultation_id": None, "error": msg,
        })
    return RedirectResponse(url="/laboratoire", status_code=303)


@router.post("/laboratoire/{request_id}/statut")
async def labo_status(request: Request, request_id: int,
                      db: Session = Depends(get_db),
                      user: User = Depends(require_roles("admin", "medecin")),
                      _: None = Depends(verify_csrf_token)):
    """Change le statut d'une demande d'analyse."""
    form_data = await request.form()
    lab_request = db.get(LabRequest, request_id)
    if lab_request:
        try:
            labo_service.change_status(db, lab_request, str(form_data.get("status", "")), user)
        except ValueError:
            pass
    return RedirectResponse(url="/laboratoire", status_code=303)


@router.post("/laboratoire/{request_id}/resultat")
async def labo_result(request: Request, request_id: int,
                      db: Session = Depends(get_db),
                      user: User = Depends(require_roles("admin", "medecin")),
                      _: None = Depends(verify_csrf_token)):
    """Enregistre le résultat d'une analyse (statut terminee)."""
    form_data = await request.form()
    lab_request = db.get(LabRequest, request_id)
    result = str(form_data.get("result", "")).strip()
    if lab_request and result:
        labo_service.save_result(db, lab_request, result, user)
    return RedirectResponse(url="/laboratoire", status_code=303)


@router.get("/patients/{patient_id}/laboratoire")
def patient_labo(request: Request, patient_id: int,
                 db: Session = Depends(get_db),
                 user: User = Depends(login_required_redirect)):
    """Analyses d'un patient (vue dossier)."""
    patient = db.query(Patient).filter(Patient.id == patient_id).first()
    if not patient:
        return RedirectResponse(url="/patients", status_code=303)
    return render(request, db, "laboratoire.html", {
        "user": user, "requests": patient.lab_requests, "statut": None,
    })
