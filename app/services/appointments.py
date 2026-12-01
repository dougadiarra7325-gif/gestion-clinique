"""Service Rendez-vous : création, chevauchement refusé, statuts, agenda."""
from datetime import date, datetime, timedelta

from sqlalchemy import and_
from sqlalchemy.orm import Session

from app.audit import log_action
from app.models import Appointment, User
from app.schemas import AppointmentCreate

ACTIVE_STATUSES = ("planifie", "confirme", "en_cours")


def has_overlap(
    db: Session,
    practitioner_id: int,
    start_at: datetime,
    end_at: datetime,
    exclude_id: int | None = None,
) -> bool:
    """Vérifie le chevauchement avec un autre RDV actif du même praticien."""
    q = db.query(Appointment).filter(
        Appointment.practitioner_id == practitioner_id,
        Appointment.archived.is_(False),
        Appointment.status.in_(ACTIVE_STATUSES),
        Appointment.start_at < end_at,
        Appointment.end_at > start_at,
    )
    if exclude_id:
        q = q.filter(Appointment.id != exclude_id)
    return db.query(q.exists()).scalar()


def create_appointment(db: Session, data: AppointmentCreate, user: User) -> Appointment:
    """Crée un RDV ; refuse le chevauchement pour le même praticien.

    Refuse aussi un RDV un jour de congé du praticien, un jour où il ne
    consulte pas, ou hors de ses heures de consultation (quand ses
    horaires sont définis dans le Planning).
    """
    from app.services import planning as planning_service

    problem = planning_service.doctor_availability(
        db, data.practitioner_id, data.start_at, data.end_at)
    if problem:
        raise ValueError(problem)
    if has_overlap(db, data.practitioner_id, data.start_at, data.end_at):
        raise ValueError("Ce praticien a déjà un rendez-vous sur ce créneau.")
    appt = Appointment(status="planifie", created_by=user.id, **data.model_dump())
    db.add(appt)
    db.flush()
    log_action(db, user, "appointment.create", "appointment", appt.id, {})
    db.commit()
    db.refresh(appt)
    return appt


def change_status(db: Session, appt: Appointment, new_status: str, user: User) -> None:
    """Change le statut d'un RDV (planifie, confirme, en_cours, termine, annule, absent)."""
    old = appt.status
    appt.status = new_status
    log_action(
        db, user, "appointment.status", "appointment", appt.id,
        {"ancien": old, "nouveau": new_status},
    )
    db.commit()


def day_agenda(db: Session, day, practitioner_id: int | None = None):
    """Agenda d'un jour (optionnellement filtré par praticien)."""
    if isinstance(day, date) and not isinstance(day, datetime):
        day = datetime.combine(day, datetime.min.time())
    start = day.replace(hour=0, minute=0, second=0, microsecond=0)
    end = day.replace(hour=23, minute=59, second=59, microsecond=999999)
    q = db.query(Appointment).filter(
        Appointment.archived.is_(False),
        Appointment.start_at >= start,
        Appointment.start_at <= end,
    )
    if practitioner_id:
        q = q.filter(Appointment.practitioner_id == practitioner_id)
    return q.order_by(Appointment.start_at).all()


def week_agenda(db: Session, week_start, practitioner_id: int | None = None):
    """Agenda d'une semaine à partir du lundi donné."""
    if isinstance(week_start, date) and not isinstance(week_start, datetime):
        week_start = datetime.combine(week_start, datetime.min.time())
    start = week_start.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=7) - timedelta(seconds=1)
    q = db.query(Appointment).filter(
        Appointment.archived.is_(False),
        Appointment.start_at >= start,
        Appointment.start_at <= end,
    )
    if practitioner_id:
        q = q.filter(Appointment.practitioner_id == practitioner_id)
    return q.order_by(Appointment.start_at).all()


def waiting_order(appointments: list) -> list:
    """Ordre de passage en salle d'attente : urgents d'abord, puis heure d'arrivée."""
    return sorted(
        appointments,
        key=lambda a: (not a.is_urgent, a.start_at),
    )
