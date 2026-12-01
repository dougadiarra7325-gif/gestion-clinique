"""Routes Archives : archivage automatique des dossiers inactifs (5 ans) + restauration."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import login_required_redirect, require_roles, verify_csrf_token
from app.models import Patient, User
from app.services import archives as archives_service
from app.ui import render

router = APIRouter()


@router.get("/archives")
def archives_page(request: Request, db: Session = Depends(get_db),
                  user: User = Depends(require_roles("admin", "reception"))):
    """Page Archives : l'archivage automatique s'exécute à chaque visite.

    Les patients sans consultation ni rendez-vous depuis 5 ans sont
    archivés (soft delete, rien n'est supprimé) et apparaissent ici.
    """
    newly_archived = archives_service.archive_inactive_patients(db, user, years=5)
    archived = archives_service.list_archived(db)
    return render(request, db, "archives.html", {
        "user": user, "archived": archived,
        "newly_archived": newly_archived,
    })


@router.post("/archives/{patient_id}/restaurer")
def archive_restore(request: Request, patient_id: int,
                    db: Session = Depends(get_db),
                    user: User = Depends(require_roles("admin", "reception")),
                    _: None = Depends(verify_csrf_token)):
    """Restaure un dossier archivé (il redevient visible partout)."""
    patient = db.get(Patient, patient_id)
    if patient and patient.archived:
        archives_service.restore_patient(db, patient, user)
    return RedirectResponse(url="/archives", status_code=303)
