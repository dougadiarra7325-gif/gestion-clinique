"""Service Rapports : activité du jour/mois, chiffre d'affaires, impayés."""
from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import Appointment, Consultation, Invoice, Payment, Practitioner


def _day_bounds(day: date) -> tuple[datetime, datetime]:
    """Bornes [00:00, 23:59:59] d'une journée."""
    start = datetime(day.year, day.month, day.day)
    end = start + timedelta(days=1) - timedelta(seconds=1)
    return start, end


def daily_activity(db: Session, day: date) -> dict:
    """Activité d'une journée : RDV, consultations, encaissements, impayés."""
    start, end = _day_bounds(day)
    appointments = db.query(Appointment).filter(
        Appointment.archived.is_(False),
        Appointment.start_at >= start, Appointment.start_at <= end,
    ).count()
    consultations = db.query(Consultation).filter(
        Consultation.archived.is_(False),
        Consultation.created_at >= start, Consultation.created_at <= end,
    ).count()
    receipts = db.query(func.coalesce(func.sum(Payment.amount), 0)).filter(
        Payment.created_at >= start, Payment.created_at <= end,
    ).scalar() or 0
    unpaid = db.query(func.coalesce(func.sum(Invoice.total), 0)).filter(
        Invoice.archived.is_(False),
        Invoice.status.in_(("impayee", "partielle")),
    ).scalar() or 0
    return {
        "date": day.isoformat(),
        "appointments": appointments,
        "consultations": consultations,
        "receipts": int(receipts),
        "unpaid_total": int(unpaid),
    }


def monthly_revenue(db: Session, year: int, month: int) -> dict:
    """Chiffre d'affaires d'un mois (paiements encaissés)."""
    start = datetime(year, month, 1)
    if month == 12:
        end = datetime(year + 1, 1, 1)
    else:
        end = datetime(year, month + 1, 1)
    total = db.query(func.coalesce(func.sum(Payment.amount), 0)).filter(
        Payment.created_at >= start, Payment.created_at < end,
    ).scalar() or 0
    count = db.query(Payment).filter(
        Payment.created_at >= start, Payment.created_at < end,
    ).count()
    return {"year": year, "month": month, "revenue": int(total), "payments": count}


def unpaid_invoices(db: Session) -> list[Invoice]:
    """Factures impayées ou partiellement payées, non archivées."""
    return (
        db.query(Invoice)
        .filter(Invoice.archived.is_(False), Invoice.status.in_(("impayee", "partielle")))
        .order_by(Invoice.created_at.desc())
        .all()
    )


def consultations_by_practitioner(
    db: Session, start: datetime, end: datetime
) -> list[dict]:
    """Nombre de consultations par praticien sur une période."""
    rows = (
        db.query(
            Practitioner.speciality,
            func.count(Consultation.id).label("total"),
        )
        .join(Consultation, Consultation.practitioner_id == Practitioner.id)
        .filter(
            Consultation.archived.is_(False),
            Consultation.created_at >= start,
            Consultation.created_at <= end,
        )
        .group_by(Practitioner.id, Practitioner.speciality)
        .order_by(func.count(Consultation.id).desc())
        .all()
    )
    return [{"speciality": r[0], "total": r[1]} for r in rows]


def last_six_months_revenue(db: Session) -> list[dict]:
    """Chiffre d'affaires des 6 derniers mois (pour le graphique)."""
    today = date.today()
    result = []
    for i in range(5, -1, -1):
        month = today.month - i
        year = today.year
        while month <= 0:
            month += 12
            year -= 1
        data = monthly_revenue(db, year, month)
        result.append({"label": f"{month:02d}/{year}", **data})
    return result


def last_seven_days(db: Session) -> list[dict]:
    """Activité des 7 derniers jours : encaissements et consultations par jour.

    Utilisé pour le graphique animé du tableau de bord. « lettre » est
    l'initiale du jour en français (L, M, M, J, V, S, D), comme dans la démo.
    """
    today = date.today()
    result = []
    for i in range(6, -1, -1):
        day = today - timedelta(days=i)
        activity = daily_activity(db, day)
        result.append({
            "label": day.strftime("%d/%m"),
            "lettre": "LMMJVSD"[day.weekday()],
            "receipts": activity["receipts"],
            "consultations": activity["consultations"],
        })
    return result
