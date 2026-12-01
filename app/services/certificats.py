"""Service Certificats médicaux : aptitude, arrêt de travail, certificat médical."""
from sqlalchemy.orm import Session

from app.audit import log_action
from app.models import Certificate, User
from app.schemas import CertificateCreate


def list_certificates(db: Session) -> list[Certificate]:
    """Liste des certificats (plus récents d'abord)."""
    return (
        db.query(Certificate)
        .filter(Certificate.archived.is_(False))
        .order_by(Certificate.created_at.desc())
        .limit(100)
        .all()
    )


def create_certificate(db: Session, data: CertificateCreate, user: User) -> Certificate:
    """Crée un certificat médical.

    Un arrêt de travail exige un nombre de jours.
    """
    if data.cert_type == "arret_travail" and not data.days:
        raise ValueError("Un arrêt de travail exige un nombre de jours.")
    cert = Certificate(
        patient_id=data.patient_id,
        consultation_id=data.consultation_id,
        cert_type=data.cert_type,
        days=data.days,
        content=data.content,
        created_by=user.id,
    )
    db.add(cert)
    db.flush()
    log_action(db, user, "certificate.create", "certificate", cert.id,
               {"type": cert.cert_type})
    db.commit()
    db.refresh(cert)
    return cert
