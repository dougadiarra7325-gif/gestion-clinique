"""Routes Rendez-vous récurrents : suivi chronique, génération automatique."""
from datetime import datetime

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_roles, verify_csrf_token
from app.models import Patient, Practitioner, RecurringAppointment, User
from app.schemas import RecurringCreate
from app.services import recurrents as recurrents_service
from app.ui import render

router = APIRouter()


@router.get("/rendez-vous/recurrents")
def recurrents_list(request: Request, db: Session = Depends(get_db),
                    user: User = Depends(require_roles("admin", "reception"))):
    """Liste des rendez-vous récurrents (suivi chronique)."""
    items = recurrents_service.list_recurring(db)
    patients = db.query(Patient).filter(Patient.archived.is_(False)).order_by(
        Patient.last_name).all()
    practitioners = db.query(Practitioner).filter(
        Practitioner.is_active.is_(True)).all()
    return render(request, db, "recurrents.html", {
        "user": user, "items": items, "patients": patients,
        "practitioners": practitioners, "error": None,
    })


@router.post("/rendez-vous/recurrents")
async def recurrent_create(request: Request, db: Session = Depends(get_db),
                           user: User = Depends(require_roles("admin", "reception")),
                           _: None = Depends(verify_csrf_token)):
    """Crée un rendez-vous récurrent."""
    form_data = await request.form()
    try:
        data = RecurringCreate(
            patient_id=int(form_data.get("patient_id")),
            practitioner_id=int(form_data.get("practitioner_id")),
            reason=str(form_data.get("reason", "")).strip() or None,
            frequency_days=int(form_data.get("frequency_days", 30)),
            next_at=datetime.fromisoformat(str(form_data.get("next_at", ""))),
        )
        recurrents_service.create_recurring(db, data, user)
    except (ValidationError, ValueError, TypeError):
        pass
    return RedirectResponse(url="/rendez-vous/recurrents", status_code=303)


@router.post("/rendez-vous/recurrents/{rec_id}/desactiver")
def recurrent_deactivate(request: Request, rec_id: int,
                         db: Session = Depends(get_db),
                         user: User = Depends(require_roles("admin", "reception")),
                         _: None = Depends(verify_csrf_token)):
    """Désactive un rendez-vous récurrent."""
    rec = db.get(RecurringAppointment, rec_id)
    if rec:
        recurrents_service.deactivate_recurring(db, rec, user)
    return RedirectResponse(url="/rendez-vous/recurrents", status_code=303)


@router.post("/rendez-vous/recurrents/generer")
def recurrents_generate(request: Request, db: Session = Depends(get_db),
                        user: User = Depends(require_roles("admin", "reception")),
                        _: None = Depends(verify_csrf_token)):
    """Génère les rendez-vous récurrents échus (bouton de l'agenda)."""
    recurrents_service.generate_due(db, user)
    return RedirectResponse(url="/agenda", status_code=303)
