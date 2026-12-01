"""Routes Liste d'attente : gestion, inscription, proposition sur créneau libéré."""
from datetime import date, datetime

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import login_required_redirect, require_roles, verify_csrf_token
from app.models import Patient, Practitioner, User, WaitingListEntry
from app.schemas import WaitingListCreate
from app.services import liste_attente as liste_attente_service
from app.ui import render

router = APIRouter()


@router.get("/liste-attente")
def waiting_list_page(request: Request, praticien: int | None = None,
                      creneau_debut: str | None = None,
                      creneau_fin: str | None = None,
                      db: Session = Depends(get_db),
                      user: User = Depends(login_required_redirect)):
    """Page de gestion de la liste d'attente.

    Quand un rendez-vous vient d'être annulé, la page reçoit le créneau
    libéré (praticien + début + fin) et propose le premier de la liste
    pour ce praticien.
    """
    entries = liste_attente_service.list_waiting(db)
    patients = db.query(Patient).filter(Patient.archived.is_(False)).order_by(
        Patient.last_name).all()
    practitioners = db.query(Practitioner).filter(
        Practitioner.is_active.is_(True)).all()
    proposal = None
    freed_slot = None
    if praticien and creneau_debut and creneau_fin:
        try:
            freed_slot = {
                "practitioner_id": praticien,
                "start": datetime.fromisoformat(creneau_debut),
                "end": datetime.fromisoformat(creneau_fin),
            }
            proposal = liste_attente_service.first_for_practitioner(db, praticien)
        except ValueError:
            freed_slot = None
    return render(request, db, "liste_attente.html", {
        "user": user, "entries": entries, "patients": patients,
        "practitioners": practitioners, "proposal": proposal,
        "freed_slot": freed_slot, "today": date.today(),
    })


@router.post("/liste-attente")
async def waiting_add(request: Request, db: Session = Depends(get_db),
                      user: User = Depends(require_roles("admin", "reception", "infirmier")),
                      _: None = Depends(verify_csrf_token)):
    """Inscrit un patient sur la liste d'attente."""
    form_data = await request.form()
    try:
        desired = str(form_data.get("desired_date", "")).strip()
        data = WaitingListCreate(
            patient_id=int(form_data.get("patient_id")),
            practitioner_id=int(form_data.get("practitioner_id")),
            reason=str(form_data.get("reason", "")).strip() or None,
            desired_date=date.fromisoformat(desired) if desired else None,
        )
        liste_attente_service.add_to_waiting_list(db, data, user)
    except (ValidationError, ValueError, TypeError):
        pass
    return RedirectResponse(url="/liste-attente", status_code=303)


@router.post("/liste-attente/{entry_id}/proposer")
async def waiting_propose(request: Request, entry_id: int,
                          db: Session = Depends(get_db),
                          user: User = Depends(require_roles("admin", "reception")),
                          _: None = Depends(verify_csrf_token)):
    """Crée un rendez-vous sur le créneau libéré pour le patient en attente."""
    form_data = await request.form()
    entry = db.get(WaitingListEntry, entry_id)
    if not entry or entry.status != "en_attente":
        return RedirectResponse(url="/liste-attente", status_code=303)
    try:
        start = datetime.fromisoformat(str(form_data.get("start_at")))
        end = datetime.fromisoformat(str(form_data.get("end_at")))
        liste_attente_service.create_appointment_from_waiting(db, entry, start, end, user)
    except (ValueError, TypeError):
        pass
    return RedirectResponse(url="/liste-attente", status_code=303)


@router.post("/liste-attente/{entry_id}/annuler")
def waiting_cancel(request: Request, entry_id: int, db: Session = Depends(get_db),
                   user: User = Depends(require_roles("admin", "reception")),
                   _: None = Depends(verify_csrf_token)):
    """Retire un patient de la liste d'attente."""
    entry = db.get(WaitingListEntry, entry_id)
    if entry and entry.status == "en_attente":
        liste_attente_service.cancel_entry(db, entry, user)
    return RedirectResponse(url="/liste-attente", status_code=303)
