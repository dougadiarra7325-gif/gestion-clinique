"""Service Carnet de vaccination : vaccins du patient, rappels."""
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.audit import log_action
from app.models import Patient, User, Vaccination
from app.schemas import VaccinationCreate


def list_vaccinations(db: Session, patient_id: int) -> list[Vaccination]:
    """Carnet de vaccination d'un patient (non archivés)."""
    return (
        db.query(Vaccination)
        .filter(Vaccination.patient_id == patient_id,
                Vaccination.archived.is_(False))
        .order_by(Vaccination.date_given.desc())
        .all()
    )


def add_vaccination(db: Session, patient: Patient, data: VaccinationCreate,
                    user: User) -> Vaccination:
    """Ajoute un vaccin au carnet du patient."""
    vaccination = Vaccination(
        patient_id=patient.id, vaccine=data.vaccine, dose=data.dose,
        date_given=data.date_given, next_due=data.next_due, notes=data.notes,
        created_by=user.id,
    )
    db.add(vaccination)
    db.flush()
    log_action(db, user, "vaccination.create", "vaccination", vaccination.id,
               {"vaccin": data.vaccine, "patient_id": patient.id})
    db.commit()
    db.refresh(vaccination)
    return vaccination


def mark_done(db: Session, vaccination: Vaccination, user: User) -> None:
    """Marque un rappel de vaccin comme fait : dose administrée aujourd'hui.

    La date de la dose est mise à aujourd'hui et le rappel est effacé.
    """
    vaccination.date_given = date.today()
    vaccination.next_due = None
    log_action(db, user, "vaccination.done", "vaccination", vaccination.id, {})
    db.commit()


def archive_vaccination(db: Session, vaccination: Vaccination, user: User) -> None:
    """Retire un vaccin du carnet (soft delete)."""
    vaccination.archived = True
    log_action(db, user, "vaccination.archive", "vaccination", vaccination.id, {})
    db.commit()


def vaccines_due_soon(db: Session, days: int = 30) -> list[Vaccination]:
    """Rappels de vaccination à venir (prochaine dose dans les N jours)."""
    today = date.today()
    limit = today + timedelta(days=days)
    return (
        db.query(Vaccination)
        .filter(Vaccination.archived.is_(False))
        .filter(Vaccination.next_due.is_not(None))
        .filter(Vaccination.next_due >= today, Vaccination.next_due <= limit)
        .order_by(Vaccination.next_due)
        .all()
    )
