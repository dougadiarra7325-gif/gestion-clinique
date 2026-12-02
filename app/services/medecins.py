"""Service Médecins : praticiens, congés, statistiques par praticien."""
from datetime import date

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.audit import log_action
from app.models import Consultation, Practitioner, PractitionerLeave, User
from app.schemas import LeaveCreate
from app.services import comptes as comptes_service


def create_medecin(db: Session, admin_user: User, full_name: str,
                   username: str, email: str | None, phone: str | None,
                   speciality: str, order_number: str | None,
                   temp_password: str) -> Practitioner:
    """Inscrit un médecin : compte utilisateur (rôle médecin, mot de
    passe temporaire à changer à la 1re connexion) + fiche praticien,
    en une fois. Lève ValueError avec un message français si refusé
    (nom d'utilisateur ou e-mail déjà pris, mot de passe trop court,
    spécialité vide…)."""
    speciality = (speciality or "").strip()
    if not speciality:
        raise ValueError("La spécialité est obligatoire.")
    user = comptes_service.create_user(
        db, admin_user, username, full_name, email, temp_password,
        "medecin")
    practitioner = Practitioner(
        user_id=user.id, speciality=speciality,
        order_number=(order_number or "").strip() or None,
        phone=(phone or "").strip() or None,
        created_by=admin_user.id,
    )
    db.add(practitioner)
    db.flush()
    log_action(db, admin_user, "practitioner.create", "practitioner",
               practitioner.id,
               {"user_id": user.id, "specialite": practitioner.speciality})
    db.commit()
    db.refresh(practitioner)
    return practitioner


def is_on_leave(db: Session, practitioner_id: int, day: date) -> bool:
    """Vrai si le praticien est en congé ce jour-là.

    Vérifie les congés praticiens (practitioner_leaves) ET les congés /
    absences du module Planning (staff_leaves) : les deux chemins
    bloquent les rendez-vous.
    """
    if db.query(PractitionerLeave).filter(
        PractitionerLeave.practitioner_id == practitioner_id,
        PractitionerLeave.start_date <= day,
        PractitionerLeave.end_date >= day,
    ).first() is not None:
        return True
    practitioner = db.get(Practitioner, practitioner_id)
    if not practitioner:
        return False
    from app.models import StaffLeave

    return db.query(StaffLeave).filter(
        StaffLeave.user_id == practitioner.user_id,
        StaffLeave.start_date <= day,
        StaffLeave.end_date >= day,
    ).first() is not None


def list_leaves(db: Session, practitioner_id: int | None = None) -> list[PractitionerLeave]:
    """Liste des congés (d'un praticien si précisé)."""
    q = db.query(PractitionerLeave).order_by(PractitionerLeave.start_date.desc())
    if practitioner_id:
        q = q.filter(PractitionerLeave.practitioner_id == practitioner_id)
    return q.all()


def add_leave(db: Session, data: LeaveCreate, user: User) -> PractitionerLeave:
    """Enregistre un congé pour un praticien."""
    leave = PractitionerLeave(
        practitioner_id=data.practitioner_id, start_date=data.start_date,
        end_date=data.end_date, reason=data.reason, created_by=user.id,
    )
    db.add(leave)
    db.flush()
    log_action(db, user, "leave.create", "practitioner_leave", leave.id, {})
    db.commit()
    db.refresh(leave)
    return leave


def toggle_active(db: Session, practitioner: Practitioner, user: User) -> None:
    """Active ou désactive un praticien."""
    practitioner.is_active = not practitioner.is_active
    log_action(db, user, "practitioner.toggle", "practitioner", practitioner.id,
               {"actif": practitioner.is_active})
    db.commit()


def consultations_count(db: Session, practitioner_id: int) -> int:
    """Nombre total de consultations d'un praticien (non archivées)."""
    return db.query(func.count(Consultation.id)).filter(
        Consultation.practitioner_id == practitioner_id,
        Consultation.archived.is_(False),
    ).scalar() or 0
