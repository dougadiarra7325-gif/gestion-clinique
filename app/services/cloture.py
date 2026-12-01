"""Service Clôture de caisse : totaux du jour par méthode, ticket de clôture."""
import json
from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.audit import log_action
from app.models import CashClosing, Payment, User


def day_totals(db: Session, day: date | None = None) -> dict:
    """Totaux des paiements d'une journée, par méthode de paiement.

    Retourne : total, nombre de paiements, détail {méthode: montant}.
    """
    day = day or date.today()
    start = datetime(day.year, day.month, day.day)
    end = start + timedelta(days=1) - timedelta(seconds=1)
    rows = (
        db.query(Payment.method, func.count(Payment.id), func.coalesce(func.sum(Payment.amount), 0))
        .filter(Payment.created_at >= start, Payment.created_at <= end)
        .group_by(Payment.method)
        .all()
    )
    by_method = {method: int(total) for method, _count, total in rows}
    count = sum(int(row[1]) for row in rows)
    return {
        "date": day,
        "total": sum(by_method.values()),
        "count": count,
        "by_method": by_method,
    }


def get_closing(db: Session, day: date | None = None) -> CashClosing | None:
    """Clôture enregistrée pour une journée (une seule par jour)."""
    day = day or date.today()
    return db.query(CashClosing).filter(CashClosing.closing_date == day).first()


def close_day(db: Session, user: User, day: date | None = None) -> CashClosing:
    """Clôture la journée : enregistre les totaux par méthode (une seule par jour).

    Lève une erreur si la journée est déjà clôturée.
    """
    day = day or date.today()
    if get_closing(db, day):
        raise ValueError("Cette journée est déjà clôturée.")
    totals = day_totals(db, day)
    closing = CashClosing(
        closing_date=day,
        total=totals["total"],
        payments_count=totals["count"],
        by_method=json.dumps(totals["by_method"], ensure_ascii=False),
        created_by=user.id,
    )
    db.add(closing)
    db.flush()
    log_action(db, user, "cash.close", "cash_closing", closing.id,
               {"date": day.isoformat(), "total": totals["total"]})
    db.commit()
    db.refresh(closing)
    return closing


def closing_methods(closing: CashClosing) -> dict:
    """Détail par méthode d'une clôture enregistrée (désérialisé)."""
    try:
        return json.loads(closing.by_method or "{}")
    except (ValueError, TypeError):
        return {}
