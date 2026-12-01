"""Service Rendez-vous récurrents : suivi chronique automatique."""
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.audit import log_action
from app.models import RecurringAppointment, User
from app.schemas import RecurringCreate
from app.services.appointments import create_appointment
from app.schemas import AppointmentCreate


def list_recurring(db: Session, only_active: bool = False) -> list[RecurringAppointment]:
    """Liste des rendez-vous récurrents (actifs seulement si demandé)."""
    q = db.query(RecurringAppointment).order_by(RecurringAppointment.next_at)
    if only_active:
        q = q.filter(RecurringAppointment.active.is_(True))
    return q.all()


def create_recurring(db: Session, data: RecurringCreate, user: User) -> RecurringAppointment:
    """Crée un rendez-vous récurrent (ex : tension tous les 30 jours)."""
    recurring = RecurringAppointment(
        patient_id=data.patient_id, practitioner_id=data.practitioner_id,
        reason=data.reason, frequency_days=data.frequency_days,
        next_at=data.next_at, active=True, created_by=user.id,
    )
    db.add(recurring)
    db.flush()
    log_action(db, user, "recurring.create", "recurring_appointment",
               recurring.id, {})
    db.commit()
    db.refresh(recurring)
    return recurring


def deactivate_recurring(db: Session, recurring: RecurringAppointment,
                         user: User) -> None:
    """Désactive un rendez-vous récurrent."""
    recurring.active = False
    log_action(db, user, "recurring.deactivate", "recurring_appointment",
               recurring.id, {})
    db.commit()


def generate_due(db: Session, user: User, up_to: datetime | None = None) -> dict:
    """Génère les rendez-vous récurrents échus (prochain RDV <= aujourd'hui).

    Chaque récurrence échue crée un RDV de 30 minutes puis avance sa
    prochaine date de la fréquence. Un chevauchement ou un congé fait
    simplement sauter cette occurrence (la date avance quand même).
    Retourne le nombre de RDV créés et ignorés.
    """
    up_to = up_to or datetime.utcnow()
    created = 0
    skipped = 0
    for rec in list_recurring(db, only_active=True):
        while rec.next_at <= up_to:
            start = rec.next_at
            end = start + timedelta(minutes=30)
            try:
                create_appointment(db, AppointmentCreate(
                    patient_id=rec.patient_id, practitioner_id=rec.practitioner_id,
                    start_at=start, end_at=end, reason=rec.reason,
                    notes="Rendez-vous récurrent (suivi chronique)",
                ), user)
                created += 1
            except ValueError:
                skipped += 1
            rec.next_at = rec.next_at + timedelta(days=rec.frequency_days)
            db.commit()
    log_action(db, user, "recurring.generate", "recurring_appointment", None,
               {"crees": created, "ignores": skipped})
    db.commit()
    return {"created": created, "skipped": skipped}
