"""Service Gérant : charges, bénéfice, tableau de bord du gérant."""
from datetime import date, datetime

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.audit import log_action
from app.models import Expense, Payment, User
from app.schemas import ExpenseCreate
from app.services.reports import monthly_revenue


def _month_bounds(year: int, month: int) -> tuple[datetime, datetime]:
    """Bornes [1er du mois, 1er du mois suivant)."""
    start = datetime(year, month, 1)
    if month == 12:
        end = datetime(year + 1, 1, 1)
    else:
        end = datetime(year, month + 1, 1)
    return start, end


def list_expenses(db: Session, year: int, month: int) -> list[Expense]:
    """Charges d'un mois."""
    start, end = _month_bounds(year, month)
    return (
        db.query(Expense)
        .filter(Expense.date >= start.date(), Expense.date < end.date())
        .order_by(Expense.date.desc())
        .all()
    )


def monthly_charges(db: Session, year: int, month: int) -> int:
    """Total des charges d'un mois (en FCFA)."""
    start, end = _month_bounds(year, month)
    total = db.query(func.coalesce(func.sum(Expense.amount), 0)).filter(
        Expense.date >= start.date(), Expense.date < end.date(),
    ).scalar() or 0
    return int(total)


def add_expense(db: Session, data: ExpenseCreate, user: User) -> Expense:
    """Enregistre une charge."""
    expense = Expense(
        label=data.label, category=data.category, amount=data.amount,
        date=data.date, notes=data.notes, created_by=user.id,
    )
    db.add(expense)
    db.flush()
    log_action(db, user, "expense.create", "expense", expense.id,
               {"label": data.label, "montant": data.amount})
    db.commit()
    db.refresh(expense)
    return expense


def manager_summary(db: Session, year: int, month: int) -> dict:
    """Tableau de bord du gérant : CA, charges, bénéfice, paiements par méthode."""
    revenue = monthly_revenue(db, year, month)["revenue"]
    charges = monthly_charges(db, year, month)
    start, end = _month_bounds(year, month)
    by_method = (
        db.query(Payment.method, func.coalesce(func.sum(Payment.amount), 0))
        .filter(Payment.created_at >= start, Payment.created_at < end)
        .group_by(Payment.method)
        .all()
    )
    return {
        "year": year,
        "month": month,
        "revenue": revenue,
        "charges": charges,
        "profit": revenue - charges,
        "by_method": [{"method": m, "total": int(t)} for m, t in by_method],
        "expenses": list_expenses(db, year, month),
    }


def today_str() -> str:
    """Date du jour au format ISO (pour les formulaires)."""
    return date.today().isoformat()
