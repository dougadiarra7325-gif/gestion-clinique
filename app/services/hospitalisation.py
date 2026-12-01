"""Service Hospitalisation : admissions, sorties, occupation des lits."""
from datetime import datetime

from sqlalchemy.orm import Session

from app.audit import log_action
from app.models import Admission, User
from app.schemas import AdmissionCreate


def list_admissions(db: Session, only_current: bool = False) -> list[Admission]:
    """Liste des admissions (courantes seulement si demandé)."""
    q = db.query(Admission).filter(Admission.archived.is_(False))
    if only_current:
        q = q.filter(Admission.status == "admis")
    return q.order_by(Admission.admitted_at.desc()).all()


def current_admissions(db: Session) -> list[Admission]:
    """Patients actuellement hospitalisés."""
    return list_admissions(db, only_current=True)


def current_admission(db: Session, patient_id: int) -> Admission | None:
    """Admission en cours d'un patient (None s'il n'est pas hospitalisé)."""
    return db.query(Admission).filter(
        Admission.patient_id == patient_id,
        Admission.status == "admis",
        Admission.archived.is_(False),
    ).first()


def admit_patient(db: Session, data: AdmissionCreate, user: User) -> Admission:
    """Admet un patient (chambre + lit).

    Un patient déjà hospitalisé ne peut pas être admis une seconde fois.
    """
    if current_admission(db, data.patient_id):
        raise ValueError("Ce patient est déjà hospitalisé.")
    admission = Admission(
        patient_id=data.patient_id, room=data.room, bed=data.bed,
        status="admis", admitted_at=datetime.utcnow(),
        reason=data.reason, notes=data.notes, created_by=user.id,
    )
    db.add(admission)
    db.flush()
    log_action(db, user, "admission.create", "admission", admission.id,
               {"patient_id": data.patient_id, "chambre": data.room})
    db.commit()
    db.refresh(admission)
    return admission


def discharge_patient(db: Session, admission: Admission, user: User) -> None:
    """Sortie d'un patient hospitalisé."""
    if admission.status != "admis":
        raise ValueError("Ce patient n'est plus hospitalisé.")
    admission.status = "sorti"
    admission.discharged_at = datetime.utcnow()
    log_action(db, user, "admission.discharge", "admission", admission.id, {})
    db.commit()
