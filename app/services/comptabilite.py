"""Service Comptabilité : journal comptable du mois (recettes, dépenses, solde).

Tout est local : recettes = paiements du mois, dépenses = charges
enregistrées dans le tableau du gérant.
"""
from collections import Counter
from datetime import date, datetime

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import Payment
from app.services.gerant import list_expenses, monthly_charges
from app.services.reports import monthly_revenue


def month_bounds(year: int, month: int) -> tuple[datetime, datetime]:
    """Bornes [1er du mois, 1er du mois suivant)."""
    start = datetime(year, month, 1)
    if month == 12:
        end = datetime(year + 1, 1, 1)
    else:
        end = datetime(year, month + 1, 1)
    return start, end


def accounting_journal(db: Session, year: int, month: int) -> dict:
    """Journal comptable d'un mois : recettes par méthode, dépenses par catégorie, solde."""
    start, end = month_bounds(year, month)
    rows = (
        db.query(Payment.method, func.coalesce(func.sum(Payment.amount), 0))
        .filter(Payment.created_at >= start, Payment.created_at < end)
        .group_by(Payment.method)
        .all()
    )
    receipts_by_method = {method: int(total) for method, total in rows}
    receipts = sum(receipts_by_method.values())
    expenses = list_expenses(db, year, month)
    expenses_by_category: dict[str, int] = {}
    for expense in expenses:
        category = expense.category or "Divers"
        expenses_by_category[category] = expenses_by_category.get(category, 0) + expense.amount
    charges = monthly_charges(db, year, month)
    return {
        "year": year,
        "month": month,
        "receipts": receipts,
        "receipts_by_method": receipts_by_method,
        "payments_count": db.query(Payment).filter(
            Payment.created_at >= start, Payment.created_at < end).count(),
        "expenses": expenses,
        "expenses_by_category": expenses_by_category,
        "charges": charges,
        "balance": receipts - charges,
    }
