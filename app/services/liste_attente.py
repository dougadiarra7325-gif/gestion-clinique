"""Service Liste d'attente : inscription, proposition sur créneau libéré."""
from datetime import datetime

from sqlalchemy.orm import Session

from app.audit import log_action
from app.models import Appointment, User, WaitingListEntry
from app.schemas import WaitingListCreate
from app.services import appointments as appointments_service


def list_waiting(db: Session, only_pending: bool = True) -> list[WaitingListEntry]:
    """Liste d'attente (ordre d'arrivée : les plus anciens d'abord)."""
    q = db.query(WaitingListEntry).filter(WaitingListEntry.archived.is_(False))
    if only_pending:
        q = q.filter(WaitingListEntry.status == "en_attente")
    return q.order_by(WaitingListEntry.created_at).all()


def first_for_practitioner(db: Session, practitioner_id: int) -> WaitingListEntry | None:
    """Premier patient en attente pour un praticien (ordre d'arrivée)."""
    return (
        db.query(WaitingListEntry)
        .filter(WaitingListEntry.archived.is_(False),
                WaitingListEntry.status == "en_attente",
                WaitingListEntry.practitioner_id == practitioner_id)
        .order_by(WaitingListEntry.created_at)
        .first()
    )


def add_to_waiting_list(db: Session, data: WaitingListCreate,
                        user: User) -> WaitingListEntry:
    """Inscrit un patient sur la liste d'attente d'un praticien."""
    entry = WaitingListEntry(
        patient_id=data.patient_id,
        practitioner_id=data.practitioner_id,
        reason=data.reason,
        desired_date=data.desired_date,
        status="en_attente",
        created_by=user.id,
    )
    db.add(entry)
    db.flush()
    log_action(db, user, "waiting.add", "waiting_list", entry.id, {})
    db.commit()
    db.refresh(entry)
    return entry


def create_appointment_from_waiting(db: Session, entry: WaitingListEntry,
                                    start_at: datetime, end_at: datetime,
                                    user: User) -> Appointment:
    """Crée un rendez-vous sur un créneau libéré pour le premier de la liste.

    Le créneau est vérifié (pas de chevauchement) ; l'entrée passe en
    « contacte ». Lève une erreur si le créneau est déjà pris.
    """
    from app.schemas import AppointmentCreate

    appt = appointments_service.create_appointment(
        db,
        AppointmentCreate(
            patient_id=entry.patient_id,
            practitioner_id=entry.practitioner_id,
            start_at=start_at,
            end_at=end_at,
            reason=entry.reason,
            notes="Créneau libéré — liste d'attente",
        ),
        user,
    )
    entry.status = "contacte"
    log_action(db, user, "waiting.propose", "waiting_list", entry.id,
               {"rdv": appt.id})
    db.commit()
    return appt


def cancel_entry(db: Session, entry: WaitingListEntry, user: User) -> None:
    """Retire un patient de la liste d'attente (annulation)."""
    entry.status = "annule"
    log_action(db, user, "waiting.cancel", "waiting_list", entry.id, {})
    db.commit()
