"""Service Consentements éclairés : création, liste, export PDF."""
from sqlalchemy.orm import Session

from app.audit import log_action
from app.models import Consent, User
from app.schemas import ConsentCreate


def list_consents(db: Session) -> list[Consent]:
    """Liste des consentements signés (plus récents d'abord)."""
    return (
        db.query(Consent)
        .filter(Consent.archived.is_(False))
        .order_by(Consent.created_at.desc())
        .limit(100)
        .all()
    )


def create_consent(db: Session, data: ConsentCreate, user: User) -> Consent:
    """Crée un consentement éclairé signé."""
    consent = Consent(
        patient_id=data.patient_id,
        practitioner_id=data.practitioner_id,
        consultation_id=data.consultation_id,
        act_type=data.act_type,
        consent_text=data.consent_text,
        signer_name=data.signer_name,
        signed_at=data.signed_at,
        created_by=user.id,
    )
    db.add(consent)
    db.flush()
    log_action(db, user, "consent.create", "consent", consent.id,
               {"acte": consent.act_type})
    db.commit()
    db.refresh(consent)
    return consent
