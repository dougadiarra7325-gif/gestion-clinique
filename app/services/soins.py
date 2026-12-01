"""Service Soins infirmiers : pansements, injections, perfusions à suivre."""
from datetime import date

from sqlalchemy.orm import Session

from app.audit import log_action
from app.models import NursingCare, User
from app.schemas import NursingCareCreate


def list_cares(db: Session, only_pending: bool = False) -> list[NursingCare]:
    """Liste des soins infirmiers (à venir d'abord, plus récents ensuite)."""
    q = db.query(NursingCare).filter(NursingCare.archived.is_(False))
    if only_pending:
        q = q.filter(NursingCare.status == "a_faire")
    return q.order_by(NursingCare.scheduled_date, NursingCare.created_at).all()


def today_cares(db: Session) -> list[NursingCare]:
    """Soins à faire aujourd'hui."""
    return (
        db.query(NursingCare)
        .filter(NursingCare.archived.is_(False),
                NursingCare.status == "a_faire",
                NursingCare.scheduled_date == date.today())
        .order_by(NursingCare.created_at)
        .all()
    )


def create_care(db: Session, data: NursingCareCreate, user: User) -> NursingCare:
    """Crée un soin infirmier à suivre (statut initial : à faire)."""
    care = NursingCare(
        patient_id=data.patient_id,
        care_type=data.care_type,
        scheduled_date=data.scheduled_date,
        nurse=data.nurse,
        notes=data.notes,
        status="a_faire",
        created_by=user.id,
    )
    db.add(care)
    db.flush()
    log_action(db, user, "nursing.create", "nursing_care", care.id,
               {"type": care.care_type})
    db.commit()
    db.refresh(care)
    return care


def mark_done(db: Session, care: NursingCare, user: User) -> NursingCare:
    """Marque un soin comme fait."""
    if care.status == "fait":
        raise ValueError("Ce soin est déjà fait.")
    care.status = "fait"
    log_action(db, user, "nursing.done", "nursing_care", care.id, {})
    db.commit()
    db.refresh(care)
    return care


def mark_pending(db: Session, care: NursingCare, user: User) -> NursingCare:
    """Remet un soin en « à faire » (erreur de saisie)."""
    care.status = "a_faire"
    log_action(db, user, "nursing.reopen", "nursing_care", care.id, {})
    db.commit()
    db.refresh(care)
    return care
