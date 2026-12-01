"""Page d'accueil : tableau de bord (RDV du jour, encaissements, alertes stock).

Alertes en rouge : stock faible, médicaments périmés, rappels de
vaccination, factures impayées. Graphique animé des 7 derniers jours.
"""
from datetime import date

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import login_required_redirect, verify_csrf_token
from app.models import User
from app.services import backup as backup_service
from app.services import pharmacy as pharmacy_service
from app.services import reports as reports_service
from app.services import vaccination as vaccination_service
from app.services.appointments import day_agenda
from app.ui import render

router = APIRouter()


@router.get("/")
def dashboard(request: Request, db: Session = Depends(get_db),
              user: User = Depends(login_required_redirect)):
    """Tableau de bord : RDV du jour, patients en attente, encaissements, alertes."""
    today = date.today()
    agenda = day_agenda(db, today)
    waiting = [a for a in agenda if a.status in ("planifie", "confirme")]
    activity = reports_service.daily_activity(db, today)
    alerts = pharmacy_service.low_stock_medications(db)
    expired = pharmacy_service.expired_medications(db)
    vaccines_due = vaccination_service.vaccines_due_soon(db, days=30)
    seven_days = reports_service.last_seven_days(db)
    max_receipts = max((d["receipts"] for d in seven_days), default=0)
    restore_notice = backup_service.get_auto_restore_notice(db)
    return render(request, db, "dashboard.html", {
        "user": user,
        "agenda": agenda,
        "waiting": waiting,
        "activity": activity,
        "alerts": alerts,
        "expired": expired,
        "vaccines_due": vaccines_due,
        "seven_days": seven_days,
        "max_receipts": max_receipts or 1,
        "restore_notice": restore_notice,
    })


@router.post("/fermer-avis-restauration")
def dismiss_restore_notice(request: Request, db: Session = Depends(get_db),
                           user: User = Depends(login_required_redirect),
                           _: None = Depends(verify_csrf_token)):
    """Ferme l'avis de restauration automatique (tableau de bord)."""
    backup_service.clear_auto_restore_notice(db)
    db.commit()
    return RedirectResponse(url="/", status_code=303)
