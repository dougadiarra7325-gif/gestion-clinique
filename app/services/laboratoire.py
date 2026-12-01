"""Service Laboratoire : demandes d'analyses et résultats."""
from sqlalchemy.orm import Session

from app.audit import log_action
from app.models import LabRequest, User
from app.schemas import LabRequestCreate

STATUSES = ("demandee", "en_cours", "terminee")


def list_requests(db: Session, status: str | None = None) -> list[LabRequest]:
    """Liste des demandes d'analyses (filtrées par statut si demandé)."""
    q = db.query(LabRequest).filter(LabRequest.archived.is_(False))
    if status:
        q = q.filter(LabRequest.status == status)
    return q.order_by(LabRequest.created_at.desc()).all()


def create_request(db: Session, data: LabRequestCreate, user: User) -> LabRequest:
    """Crée une demande d'analyse."""
    request = LabRequest(
        patient_id=data.patient_id, consultation_id=data.consultation_id,
        test_name=data.test_name, status="demandee", created_by=user.id,
    )
    db.add(request)
    db.flush()
    log_action(db, user, "lab.create", "lab_request", request.id,
               {"analyse": data.test_name})
    db.commit()
    db.refresh(request)
    return request


def change_status(db: Session, request: LabRequest, new_status: str,
                  user: User) -> None:
    """Change le statut d'une demande d'analyse."""
    if new_status not in STATUSES:
        raise ValueError("Statut d'analyse invalide.")
    old = request.status
    request.status = new_status
    log_action(db, user, "lab.status", "lab_request", request.id,
               {"ancien": old, "nouveau": new_status})
    db.commit()


def save_result(db: Session, request: LabRequest, result: str,
                user: User) -> None:
    """Enregistre le résultat d'une analyse (statut terminee)."""
    request.result = result
    request.status = "terminee"
    log_action(db, user, "lab.result", "lab_request", request.id, {})
    db.commit()
