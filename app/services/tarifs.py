"""Service Tarifs des actes : actes configurables pour la facturation."""
from sqlalchemy.orm import Session

from app.audit import log_action
from app.models import Acte, User
from app.schemas import ActeCreate


def list_actes(db: Session, only_active: bool = False) -> list[Acte]:
    """Liste des actes (actifs seulement si demandé)."""
    q = db.query(Acte).order_by(Acte.label)
    if only_active:
        q = q.filter(Acte.active.is_(True))
    return q.all()


def create_acte(db: Session, data: ActeCreate, user: User) -> Acte:
    """Crée un tarif d'acte."""
    acte = Acte(label=data.label, category=data.category, price=data.price,
                active=True, created_by=user.id)
    db.add(acte)
    db.flush()
    log_action(db, user, "acte.create", "acte", acte.id, {"label": acte.label})
    db.commit()
    db.refresh(acte)
    return acte


def total_from_actes(db: Session, acte_ids: list[int],
                     insurance_id: int | None = None) -> int:
    """Total d'une facture calculée depuis une liste de tarifs d'actes.

    Avec une assurance conventionnée, le tarif conventionné remplace
    le tarif normal pour chaque acte.
    """
    total = 0
    for acte_id in acte_ids:
        price = price_for_acte(db, acte_id, insurance_id)
        if price is not None:
            total += price
    return total


def price_for_acte(db: Session, acte_id: int,
                   insurance_id: int | None = None) -> int | None:
    """Prix d'un acte : tarif conventionné si l'assurance en a un, sinon tarif normal."""
    from app.services.conventions import price_for_acte as _convention_price

    return _convention_price(db, acte_id, insurance_id)


def archive_acte(db: Session, acte: Acte, user: User) -> None:
    """Désactive un acte (soft delete : il reste sur les anciennes factures)."""
    acte.active = False
    log_action(db, user, "acte.archive", "acte", acte.id, {"label": acte.label})
    db.commit()
