"""Page d'accueil : tableau de bord (comme dans la démo web).

4 cartes : rendez-vous du jour, consultations du jour, recettes du jour
(avec le total du mois), patients enregistrés. Bandeau « patient perdu
de vue », activité des 7 derniers jours (deux graphiques : recettes et
consultations), rendez-vous du jour, dernières consultations. Alertes
en rouge : stock faible, médicaments périmés, rappels de vaccination,
factures impayées.
"""
from datetime import date

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import login_required_redirect, verify_csrf_token
from app.models import Consultation, Invoice, Patient, User
from app.services import backup as backup_service
from app.services import patients as patients_service
from app.services import pharmacy as pharmacy_service
from app.services import reports as reports_service
from app.services import vaccination as vaccination_service
from app.services.appointments import day_agenda
from app.ui import render

router = APIRouter()


@router.get("/")
def dashboard(request: Request, db: Session = Depends(get_db),
              user: User = Depends(login_required_redirect)):
    """Tableau de bord : 4 cartes, patients perdus de vue, 7 jours, RDV, consultations."""
    today = date.today()
    agenda = day_agenda(db, today)
    waiting = [a for a in agenda if a.status in ("planifie", "confirme")]
    activity = reports_service.daily_activity(db, today)
    revenue_month = reports_service.monthly_revenue(db, today.year, today.month)
    patients_total = db.query(Patient).filter(
        Patient.archived.is_(False)).count()
    lost = patients_service.lost_patients(db, months=3)
    alerts = pharmacy_service.low_stock_medications(db)
    expired = pharmacy_service.expired_medications(db)
    vaccines_due = vaccination_service.vaccines_due_soon(db, days=30)
    seven_days = reports_service.last_seven_days(db)
    max_receipts = max((d["receipts"] for d in seven_days), default=0)
    max_consultations = max((d["consultations"] for d in seven_days),
                            default=0)
    recent = (db.query(Consultation)
              .filter(Consultation.archived.is_(False))
              .order_by(Consultation.created_at.desc())
              .limit(6).all())
    recent_consultations = []
    for consultation in recent:
        patient = db.query(Patient).filter(
            Patient.id == consultation.patient_id).first()
        invoice = db.query(Invoice).filter(
            Invoice.consultation_id == consultation.id).first()
        recent_consultations.append({
            "consultation": consultation,
            "patient": patient,
            "fee": invoice.total if invoice else 0,
        })
    restore_notice = backup_service.get_auto_restore_notice(db)
    return render(request, db, "dashboard.html", {
        "user": user,
        "agenda": agenda,
        "waiting": waiting,
        "activity": activity,
        "revenue_month": revenue_month["revenue"],
        "patients_total": patients_total,
        "lost_patients": lost,
        "alerts": alerts,
        "expired": expired,
        "vaccines_due": vaccines_due,
        "seven_days": seven_days,
        "max_receipts": max_receipts or 1,
        "max_consultations": max_consultations or 1,
        "recent_consultations": recent_consultations,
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
