"""Service Archives : archivage automatique des dossiers inactifs (5 ans).

Soft delete uniquement : rien n'est supprimé, un dossier archivé peut
toujours être restauré.
"""
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.audit import log_action
from app.models import Acte, Patient, User
from app.services.patients import last_visit


def archive_inactive_patients(db: Session, user: User,
                              years: int = 5) -> list[Patient]:
    """Archive automatiquement les patients sans visite depuis `years` ans.

    La dernière visite est la plus récente entre consultation et RDV
    (l'inscription ne compte pas) ; un patient jamais vu est archivé
    aussi. Retourne les patients archivés par cet appel.
    """
    threshold = datetime.now() - timedelta(days=365 * years)
    archived = []
    for patient in db.query(Patient).filter(Patient.archived.is_(False)).all():
        last = last_visit(db, patient)
        if last is None or last < threshold:
            patient.archived = True
            archived.append(patient)
            log_action(db, user, "patient.auto_archive", "patient", patient.id,
                       {"derniere_visite": last.strftime("%Y-%m-%d") if last else None})
    db.commit()
    return archived


def list_archived(db: Session) -> list[Patient]:
    """Dossiers archivés (les plus récemment archivés d'abord)."""
    return (
        db.query(Patient)
        .filter(Patient.archived.is_(True))
        .order_by(Patient.updated_at.desc())
        .all()
    )


def restore_patient(db: Session, patient: Patient, user: User) -> Patient:
    """Restaure un dossier archivé (il redevient visible partout)."""
    patient.archived = False
    log_action(db, user, "patient.restore", "patient", patient.id, {})
    db.commit()
    db.refresh(patient)
    return patient


def list_archived_actes(db: Session) -> list[Acte]:
    """Actes archivés (par ordre alphabétique)."""
    return (
        db.query(Acte)
        .filter(Acte.archived.is_(True))
        .order_by(Acte.label)
        .all()
    )


def restore_acte(db: Session, acte: Acte, user: User) -> Acte:
    """Restaure un acte archivé (il revient sur la page Actes, actif)."""
    acte.archived = False
    acte.active = True
    log_action(db, user, "acte.restore", "acte", acte.id,
               {"label": acte.label})
    db.commit()
    db.refresh(acte)
    return acte
