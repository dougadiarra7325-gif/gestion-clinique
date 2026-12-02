"""Service Tarifs des actes : actes configurables pour la facturation."""
from sqlalchemy.orm import Session

from app.audit import log_action
from app.models import Acte, InsuranceRate, User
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
    """Désactive un acte (soft delete : il reste sur les anciennes factures).

    L'acte archivé quitte la page Actes et apparaît dans les Archives,
    d'où on peut le restaurer. Ses tarifs conventionnés sont gardés
    (contrairement à la suppression, qui les efface).
    """
    acte.active = False
    acte.archived = True
    log_action(db, user, "acte.archive", "acte", acte.id, {"label": acte.label})
    db.commit()


def supprimer_tous_actes(db: Session, user: User) -> int:
    """Supprime DÉFINITIVEMENT tous les actes d'un coup
    (« Supprimer tout », v1.0.6, règle finale : « Supprimer » ne
    désactive jamais).

    La page Actes devient vide ; les actes sont effacés de la base avec
    leurs tarifs conventionnés (comme pour une suppression
    individuelle). Une seule ligne de journal trace l'opération
    (« actes.tout_supprimer »). Pour garder des actes sans les
    supprimer, on les ARCHIVE un par un (bouton « Archiver »).
    Renvoie le nombre d'actes supprimés.
    """
    actes = db.query(Acte).filter(Acte.archived.is_(False)).all()
    for acte in actes:
        db.query(InsuranceRate).filter(
            InsuranceRate.acte_id == acte.id).delete(
                synchronize_session=False)
        db.delete(acte)
    log_action(db, user, "actes.tout_supprimer", "acte", None,
               {"actes": len(actes),
                "noms": ", ".join(a.label for a in actes)})
    db.commit()
    return len(actes)
