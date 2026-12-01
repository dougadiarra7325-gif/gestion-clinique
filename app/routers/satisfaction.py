"""Routes Satisfaction : fiche après consultation + tableau de bord qualité."""
from datetime import date

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import login_required_redirect, require_roles, verify_csrf_token
from app.models import Consultation, SatisfactionSurvey, User
from app.schemas import SatisfactionCreate
from app.services import satisfaction as satisfaction_service
from app.ui import render

router = APIRouter()


@router.get("/consultations/{consult_id}/satisfaction")
def satisfaction_new(request: Request, consult_id: int,
                     db: Session = Depends(get_db),
                     user: User = Depends(login_required_redirect)):
    """Fiche de satisfaction simple après une consultation (note 1 à 5)."""
    consultation = db.get(Consultation, consult_id)
    if not consultation or consultation.archived:
        return RedirectResponse(url="/consultations", status_code=303)
    existing = (
        db.query(SatisfactionSurvey)
        .filter(SatisfactionSurvey.consultation_id == consult_id)
        .first()
    )
    if existing:
        return RedirectResponse(url=f"/consultations/{consult_id}", status_code=303)
    return render(request, db, "satisfaction_form.html",
                  {"user": user, "consultation": consultation, "error": None})


@router.post("/consultations/{consult_id}/satisfaction")
async def satisfaction_create(request: Request, consult_id: int,
                              db: Session = Depends(get_db),
                              user: User = Depends(login_required_redirect),
                              _: None = Depends(verify_csrf_token)):
    """Enregistre la fiche de satisfaction (une seule par consultation)."""
    consultation = db.get(Consultation, consult_id)
    if not consultation or consultation.archived:
        return RedirectResponse(url="/consultations", status_code=303)
    form_data = await request.form()
    try:
        data = SatisfactionCreate(
            rating=int(form_data.get("rating", 0) or 0),
            comment=str(form_data.get("comment", "")).strip() or None,
        )
        satisfaction_service.save_survey(db, consultation, data, user)
    except (ValidationError, ValueError) as exc:
        msg = exc.errors()[0]["msg"] if isinstance(exc, ValidationError) else str(exc)
        return render(request, db, "satisfaction_form.html",
                      {"user": user, "consultation": consultation, "error": msg})
    return RedirectResponse(url=f"/consultations/{consult_id}", status_code=303)


@router.get("/qualite")
def quality_page(request: Request, annee: int | None = None,
                 mois: int | None = None,
                 db: Session = Depends(get_db),
                 user: User = Depends(require_roles("admin", "medecin"))):
    """Tableau de bord qualité : score moyen par praticien et par mois."""
    today = date.today()
    year = annee or today.year
    month = mois or None
    if month is not None and (month < 1 or month > 12):
        month = None
    dashboard = satisfaction_service.quality_dashboard(db, year, month)
    return render(request, db, "qualite.html",
                  {"user": user, "dashboard": dashboard})
