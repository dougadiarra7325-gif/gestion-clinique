"""Routes Clôture de caisse : totaux du jour par méthode, clôture, ticket."""
from datetime import date

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import login_required_redirect, require_roles, verify_csrf_token
from app.models import CashClosing, User
from app.pdf import _clinic_info, closing_ticket_pdf
from app.services import cloture as cloture_service
from app.ui import render

router = APIRouter()


@router.get("/cloture")
def closing_page(request: Request, db: Session = Depends(get_db),
                 user: User = Depends(require_roles("admin", "caissier"))):
    """Clôture de caisse du jour : totaux par méthode + bouton de clôture."""
    today = date.today()
    totals = cloture_service.day_totals(db, today)
    closing = cloture_service.get_closing(db, today)
    history = (
        db.query(CashClosing)
        .order_by(CashClosing.closing_date.desc())
        .limit(30)
        .all()
    )
    return render(request, db, "cloture.html", {
        "user": user, "totals": totals, "closing": closing,
        "history": history, "error": None,
    })


@router.post("/cloture")
def close_today(request: Request, db: Session = Depends(get_db),
                user: User = Depends(require_roles("admin", "caissier")),
                _: None = Depends(verify_csrf_token)):
    """Bouton « Clôturer la journée » : enregistre la clôture du jour."""
    try:
        cloture_service.close_day(db, user)
    except ValueError:
        pass
    return RedirectResponse(url="/cloture", status_code=303)


@router.get("/cloture/{closing_id}/ticket.pdf")
def closing_ticket(request: Request, closing_id: int,
                   db: Session = Depends(get_db),
                   user: User = Depends(require_roles("admin", "caissier"))):
    """Ticket de clôture imprimable (PDF)."""
    closing = db.get(CashClosing, closing_id)
    if not closing:
        return RedirectResponse(url="/cloture", status_code=303)
    clinic = _clinic_info(db)
    pdf = closing_ticket_pdf(
        closing, cloture_service.closing_methods(closing),
        clinic["name"], clinic["phone"], clinic["address"],
        logo_path=clinic["logo_path"],
    )
    return Response(
        content=pdf, media_type="application/pdf",
        headers={"Content-Disposition":
                 f"inline; filename=cloture-{closing.closing_date.isoformat()}.pdf"},
    )
