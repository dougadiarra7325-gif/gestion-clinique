"""Routes Gérant : chiffre d'affaires, charges, bénéfice (admin)."""
from datetime import date

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_roles, verify_csrf_token
from app.models import User
from app.schemas import ExpenseCreate
from app.services import gerant as gerant_service
from app.services import reports as reports_service
from app.ui import render

router = APIRouter()


@router.get("/gerant")
def manager_page(request: Request, annee: int | None = None,
                 mois: int | None = None, db: Session = Depends(get_db),
                 user: User = Depends(require_roles("admin"))):
    """Tableau de bord du gérant : CA, charges, bénéfice, méthodes de paiement."""
    today = date.today()
    year = annee or today.year
    month = mois or today.month
    if month < 1 or month > 12:
        month = today.month
    summary = gerant_service.manager_summary(db, year, month)
    from datetime import datetime

    month_start = datetime(year, month, 1)
    if month == 12:
        month_end = datetime(year + 1, 1, 1)
    else:
        month_end = datetime(year, month + 1, 1)
    by_practitioner = reports_service.consultations_by_practitioner(
        db, month_start, month_end)
    six_months = reports_service.last_six_months_revenue(db)
    return render(request, db, "gerant.html", {
        "user": user, "summary": summary, "by_practitioner": by_practitioner,
        "six_months": six_months, "today": today.isoformat(),
    })


@router.post("/gerant/charges")
async def expense_create(request: Request, db: Session = Depends(get_db),
                         user: User = Depends(require_roles("admin")),
                         _: None = Depends(verify_csrf_token)):
    """Enregistre une charge (loyer, salaires, fournitures…)."""
    form_data = await request.form()
    try:
        data = ExpenseCreate(
            label=str(form_data.get("label", "")).strip(),
            category=str(form_data.get("category", "")).strip() or None,
            amount=int(form_data.get("amount", 0) or 0),
            date=date.fromisoformat(str(form_data.get("date", ""))),
            notes=str(form_data.get("notes", "")).strip() or None,
        )
        gerant_service.add_expense(db, data, user)
    except (ValidationError, ValueError, TypeError):
        pass
    return RedirectResponse(url="/gerant", status_code=303)
