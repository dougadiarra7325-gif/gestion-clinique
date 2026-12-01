"""Service Conventions assurances : assurances et tarifs conventionnés par acte."""
from sqlalchemy.orm import Session

from app.audit import log_action
from app.models import Acte, Insurance, InsuranceRate, User
from app.schemas import InsuranceCreate, InsuranceRateCreate


def list_insurances(db: Session) -> list[Insurance]:
    """Liste des assurances (non archivées)."""
    return (
        db.query(Insurance)
        .filter(Insurance.archived.is_(False))
        .order_by(Insurance.name)
        .all()
    )


def create_insurance(db: Session, data: InsuranceCreate, user: User) -> Insurance:
    """Crée une assurance conventionnée (nom unique)."""
    existing = (
        db.query(Insurance)
        .filter(Insurance.name.ilike(data.name.strip()))
        .first()
    )
    if existing and not existing.archived:
        raise ValueError("Cette assurance existe déjà.")
    insurance = Insurance(name=data.name.strip(), notes=data.notes,
                          created_by=user.id)
    db.add(insurance)
    db.flush()
    log_action(db, user, "insurance.create", "insurance", insurance.id,
               {"nom": insurance.name})
    db.commit()
    db.refresh(insurance)
    return insurance


def set_rate(db: Session, insurance: Insurance, data: InsuranceRateCreate,
             user: User) -> InsuranceRate:
    """Définit (ou met à jour) le tarif conventionné d'un acte pour une assurance."""
    acte = db.get(Acte, data.acte_id)
    if not acte or not acte.active:
        raise ValueError("Acte introuvable ou archivé.")
    rate = (
        db.query(InsuranceRate)
        .filter(InsuranceRate.insurance_id == insurance.id,
                InsuranceRate.acte_id == data.acte_id)
        .first()
    )
    if rate:
        rate.price = data.price
    else:
        rate = InsuranceRate(insurance_id=insurance.id, acte_id=data.acte_id,
                             price=data.price, created_by=user.id)
        db.add(rate)
    db.flush()
    log_action(db, user, "insurance.rate", "insurance", insurance.id,
               {"acte": acte.label, "prix": data.price})
    db.commit()
    db.refresh(rate)
    return rate


def delete_rate(db: Session, rate: InsuranceRate, user: User) -> None:
    """Supprime un tarif conventionné (l'acte repasse au tarif normal)."""
    db.delete(rate)
    log_action(db, user, "insurance.rate_delete", "insurance",
               rate.insurance_id, {"acte_id": rate.acte_id})
    db.commit()


def price_for_acte(db: Session, acte_id: int,
                   insurance_id: int | None = None) -> int | None:
    """Prix d'un acte : tarif conventionné si l'assurance en a un, sinon tarif normal.

    Retourne None si l'acte n'existe pas ou est archivé.
    """
    acte = db.get(Acte, acte_id)
    if not acte or not acte.active:
        return None
    if insurance_id:
        rate = (
            db.query(InsuranceRate)
            .filter(InsuranceRate.insurance_id == insurance_id,
                    InsuranceRate.acte_id == acte_id)
            .first()
        )
        if rate:
            return rate.price
    return acte.price


def rates_map(db: Session) -> dict[int, dict[int, int]]:
    """Tarifs conventionnés : {insurance_id: {acte_id: prix}} (pour le formulaire)."""
    result: dict[int, dict[int, int]] = {}
    for rate in db.query(InsuranceRate).all():
        result.setdefault(rate.insurance_id, {})[rate.acte_id] = rate.price
    return result
